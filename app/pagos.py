from decimal import Decimal

from flask import Blueprint, request, url_for

from app import csrf, db
from app.cuentas_mp import sdk_de
from app.models import Cancha, EstadoTurno, Turno
from app.tiempo import ahora_local

bp = Blueprint("pagos", __name__, url_prefix="/pagos")


def sdk_del_turno(turno):
    """El SDK con la cuenta del complejo donde se juega el turno, o None."""
    return sdk_de(db.session.get(Cancha, turno.cancha_id).complejo_id)


def crear_link_pago(sdk, turno, cancha, monto):
    """Crea la orden de pago en MP. Devuelve (id, link para pagar)."""
    volver = url_for("reservas.confirmado", codigo=turno.codigo_reserva, _external=True)
    quedan = turno.vence_sena - ahora_local()
    minutos = max(int(quedan.total_seconds() // 60), 1)
    importe = f"{monto:.2f}"   # Orders pide los montos como texto: "15000.00"
    respuesta = sdk.order().create({
        "type": "online",
        "processing_mode": "manual",
        "total_amount": importe,
        "external_reference": turno.codigo_reserva,
        "items": [{
            "title": f"Seña {cancha.complejo.nombre}, {cancha.nombre} "
                     f"{turno.fecha:%d/%m} {turno.hora_inicio:%H:%M}",
            "unit_price": importe,
            "quantity": 1,
        }],
        "config": {
            "online": {"success_url": f"{volver}?ok=1", "failure_url": volver, "pending_url": volver,
                       "auto_return": "approved"},
            # Sin Rapipago ni Pago Fácil: se acreditan cuando el turno ya venció
            "payment_method": {"not_allowed_types": ["ticket"]},
        },
        # El link vence junto con el plazo de la seña ("PT15M" = 15 minutos)
        "expiration_time": f"PT{minutos}M",
    })
    if respuesta["status"] not in (200, 201):
        raise RuntimeError(f"MP rechazó el pago: {respuesta['response']}")
    return respuesta["response"]["id"], respuesta["response"]["checkout_url"]


def link_vigente(sdk, turno):
    """El link de la orden que ya se creó para este turno, si todavía se puede pagar."""
    if not turno.mp_order_id:
        return None
    orden = sdk.order().get(turno.mp_order_id)["response"]
    return orden.get("checkout_url") if orden.get("status") in ("created", "action_required") else None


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
    orden = sdk.order().get(turno.mp_order_id)["response"]
    if orden.get("external_reference") != turno.codigo_reserva:
        orden = {}
    # La orden puede seguir en "created" un rato después de pagada: por eso se miran también los pagos
    pagos = buscar_pagos(sdk, turno, pago_id)
    aprobado = next((p for p in pagos if p["status"] == "approved"), None)
    if orden.get("status") == "processed" and orden.get("status_detail") != "refunded":
        pagado = orden["total_paid_amount"]
    else:
        pagado = aprobado and aprobado["transaction_amount"]
    if pagado:
        # El aviso de MP y el ticket pueden llegar juntos: el bloqueo evita registrarla dos veces
        db.session.refresh(turno, with_for_update=True)
        if turno.estado == EstadoTurno.PENDIENTE_SENA:
            turno.registrar_pago(Decimal(str(pagado)))
        db.session.commit()
        return "processed"
    if (orden.get("status") == "processing"
            or any(p["status"] in ("pending", "in_process", "authorized") for p in pagos)):
        return "processing"
    return None


@bp.route("/aviso", methods=["POST"])
@csrf.exempt   # MP no envía token CSRF
def aviso():
    """MP avisa que cambió una orden. No se confía en el aviso: solo dispara la consulta a MP."""
    cuerpo = request.get_json(silent=True)
    datos = cuerpo.get("data") if isinstance(cuerpo, dict) else None
    codigo = datos.get("external_reference") if isinstance(datos, dict) else None
    # Sin el código, el turno se encuentra por el número de orden que viene en la dirección
    turno = (db.session.scalar(db.select(Turno).where(Turno.codigo_reserva == str(codigo or "")))
             or db.session.scalar(db.select(Turno).where(
                 Turno.mp_order_id == request.args.get("data.id", ""))))
    if turno:
        confirmar_pago(turno)
    return "", 200
