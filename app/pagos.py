from decimal import Decimal

from flask import Blueprint, request, url_for

from app import csrf, db
from app.cuentas_mp import sdk_de
from app.models import Cancha, EstadoTurno, Turno

bp = Blueprint("pagos", __name__, url_prefix="/pagos")


def sdk_del_turno(turno):
    """El SDK con la cuenta del complejo donde se juega el turno, o None."""
    return sdk_de(db.session.get(Cancha, turno.cancha_id).complejo_id)


def crear_link_pago(sdk, turno, cancha, monto):
    """Crea la preferencia de pago en MP. Devuelve (id, link para pagar)."""
    volver = url_for("reservas.confirmado", codigo=turno.codigo_reserva, _external=True)
    datos = {
        "items": [{
            "title": f"Seña {cancha.complejo.nombre}, {cancha.nombre} "
                     f"{turno.fecha:%d/%m} {turno.hora_inicio:%H:%M}",
            "unit_price": float(monto),
            "currency_id": "ARS",
            "quantity": 1,
        }],
        "external_reference": turno.codigo_reserva,
        "back_urls": {"success": f"{volver}?ok=1", "failure": volver, "pending": volver},
        # El link vence junto con el plazo de la seña
        "expires": True,
        "expiration_date_to": turno.vence_sena.isoformat(timespec="milliseconds"),
        # Sin Rapipago ni cajeros: se acreditan cuando el turno ya venció
        "payment_methods": {"excluded_payment_types": [{"id": "ticket"}, {"id": "atm"}]},
    }
    if volver.startswith("https"):   # MP no acepta estos dos con localhost
        datos["auto_return"] = "approved"
        datos["notification_url"] = url_for("pagos.aviso", codigo=turno.codigo_reserva, _external=True)
    respuesta = sdk.preference().create(datos)
    if respuesta["status"] not in (200, 201):
        raise RuntimeError(f"MP rechazó el pago: {respuesta['response']}")
    return respuesta["response"]["id"], respuesta["response"]["init_point"]


def link_vigente(sdk, turno):
    """El link de pago que ya se creó para este turno, si existe en la cuenta conectada."""
    if not turno.mp_order_id:
        return None
    respuesta = sdk.preference().get(turno.mp_order_id)
    return respuesta["response"].get("init_point") if respuesta["status"] == 200 else None


def buscar_pagos(sdk, turno, pago_id=None):
    """Los pagos del turno según MP. Con pago_id, también ese (la búsqueda puede tardar en verlo)."""
    pagos = sdk.payment().search({"external_reference": turno.codigo_reserva})["response"].get("results", [])
    if pago_id:
        pagos.append(sdk.payment().get(pago_id)["response"])
    # El pago_id viene de la dirección: se comprueba que sea de este turno
    return [p for p in pagos if p.get("external_reference") == turno.codigo_reserva]


def confirmar_pago(turno, pago_id=None):
    """Consulta en MP si la seña está paga y, si lo está, la registra.

    Devuelve "processed" (paga), "processing" (en proceso) o None.
    """
    if not turno.mp_order_id or turno.estado != EstadoTurno.PENDIENTE_SENA:
        return None
    sdk = sdk_del_turno(turno)
    if sdk is None:
        return None
    pagos = buscar_pagos(sdk, turno, pago_id)
    aprobado = next((p for p in pagos if p["status"] == "approved"), None)
    if aprobado:
        # El aviso de MP y el ticket pueden llegar juntos: el bloqueo evita registrarla dos veces
        db.session.refresh(turno, with_for_update=True)
        if turno.estado == EstadoTurno.PENDIENTE_SENA:
            turno.registrar_pago(Decimal(str(aprobado["transaction_amount"])))
        db.session.commit()
        return "processed"
    if any(p["status"] in ("pending", "in_process", "authorized") for p in pagos):
        return "processing"
    return None


@bp.route("/aviso/<codigo>", methods=["POST"])
@csrf.exempt   # MP no envía token CSRF
def aviso(codigo):
    """MP avisa que hubo un pago. No se confía en el aviso: solo dispara la consulta a MP."""
    turno = db.session.scalar(db.select(Turno).where(Turno.codigo_reserva == codigo))
    if turno:
        es_pago = request.args.get("type", request.args.get("topic")) == "payment"
        confirmar_pago(turno, request.args.get("data.id") or request.args.get("id") if es_pago else None)
    return "", 200
