from datetime import date, time, timedelta

from flask import Blueprint, current_app, flash, g, render_template, request, redirect, url_for, session

from app import db, limiter
from app.disponibilidad import cancelar_vencidos, horario_del, libres_por_tipo
from app.horarios import DIAS
from app.models import Complejo, Cancha, CuentaMP, Turno, EstadoTurno, TipoCancha
from app.mover import horas_para_mover, leer_fecha, leer_hora, mover_turno, precio_al_mover
from app.propios import buscar_propio, es_propio
from app.tiempo import ahora_local, faltan_horas, turno_empezado
from app.pagos import crear_link_pago, link_vigente, sdk_del_turno
from app.validaciones import limpiar_nombre, limpiar_telefono
from app.pagos import confirmar_pago
from app.codigos import generar_codigo
from sqlalchemy.exc import IntegrityError

# Las páginas del complejo empiezan con su slug. Las de un turno, con /reservar y el código.
bp = Blueprint("reservas", __name__)

CANCELABLES = (EstadoTurno.PENDIENTE_SENA,)
MOVIBLES = (EstadoTurno.SENADO, EstadoTurno.PAGADO)
MAX_PENDIENTES = 2
DIAS_CORTOS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


@bp.after_request
def sin_copia(respuesta):
    """Al volver con "atrás", el navegador pide la página de nuevo en vez de mostrar una copia vieja."""
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


@bp.route("/reservar/")
def inicio_viejo():
    """La dirección de antes (links y QR ya compartidos) lleva al primer complejo."""
    return redirect(url_for("reservas.elegir"))


@bp.route("/reservar/cancelar")
def cancelar_viejo():
    return redirect(url_for("reservas.cancelar", codigo=request.args.get("codigo")))


@bp.route("/<slug>/cancelar", methods=["GET", "POST"])
def cancelar():
    codigo = request.args.get("codigo", "").strip().upper()
    turno = cancha = None
    if codigo:
        turno = db.session.scalar(
            db.select(Turno).where(Turno.codigo_reserva == codigo)
        )
        if turno is None:
            flash("No encontramos ninguna reserva con ese código.")
        else:
            cancha = db.session.get(Cancha, turno.cancha_id)
            g.complejo = cancha.complejo   # el código puede ser de otro complejo

    cancelable = (turno is not None
                  and turno.estado in CANCELABLES
                  and not turno_empezado(turno.fecha, turno.hora_inicio))

    if request.method == "POST":
        if cancelable:
            turno.estado = EstadoTurno.CANCELADO
            turno.cancelado_en = ahora_local()
            turno.motivo_cancelacion = "cliente"
            db.session.commit()
            flash("Listo, tu reserva quedó cancelada.", "ok")
        else:
            flash("Tu turno ya está señado o pagado: para cancelarlo comunicate con el complejo.")
        return redirect(url_for("reservas.cancelar", codigo=codigo))

    return render_template("reservas/cancelar.html", codigo=codigo,
                           turno=turno, cancha=cancha, cancelable=cancelable,
                           mis_turnos=turnos_recordados())


def pendientes_de(telefono):
    """Cuántos turnos sin señar tiene ese teléfono en este complejo."""
    return db.session.scalar(
        db.select(db.func.count()).select_from(Turno).where(
            es_propio(Turno),
            Turno.telefono_cliente == telefono,
            Turno.estado == EstadoTurno.PENDIENTE_SENA,
        )
    )
def etiqueta_dia(dia, hoy):
    """'Hoy', 'Mañana' o 'Lun 22'."""
    if dia == hoy:
        return "Hoy"
    if dia == hoy + timedelta(days=1):
        return "Mañana"
    return f"{DIAS_CORTOS[dia.weekday()]} {dia.day}"

def recordar_reserva(codigo):
    """Guarda el código en la cookie de este navegador (las últimas 5, por 31 días)."""
    session.permanent = True   # sin esto, la cookie se borra al cerrar el navegador
    session["ultima_reserva"] = codigo
    session["reservas"] = [codigo] + session.get("reservas", [])[:4]


def turnos_recordados():
    """Turnos vigentes de este complejo que se reservaron desde este navegador."""
    return db.session.scalars(
        db.select(Turno)
        .where(es_propio(Turno),
               Turno.codigo_reserva.in_(session.get("reservas", [])),
               Turno.estado != EstadoTurno.CANCELADO,
               Turno.fecha >= ahora_local().date())
        .order_by(Turno.fecha, Turno.hora_inicio)
    ).all()


@bp.route("/<slug>/")
def elegir():
    tipos = db.session.scalars(
        db.select(TipoCancha)
        .where(es_propio(TipoCancha), TipoCancha.id.in_(db.select(Cancha.tipo_id).where(Cancha.activa)))
        .order_by(TipoCancha.nombre)
    ).all()
    hoy = ahora_local().date()
    dias = [hoy + timedelta(days=i) for i in range(Complejo.actual().dias_reserva)]

    # Tipo pedido o, si no existe, el primero
    tipo_id = request.args.get("tipo_id", type=int)
    tipo = next((t for t in tipos if t.id == tipo_id), tipos[0] if tipos else None)

    # Fecha pedida si está dentro de los días disponibles; si no, hoy
    try:
        fecha = date.fromisoformat(request.args.get("fecha", ""))
    except ValueError:
        fecha = hoy
    if fecha not in dias:
        fecha = hoy

    horas = list(libres_por_tipo(tipo.id, fecha)) if tipo else []

    return render_template(
        "reservas/elegir.html",
        tipos=tipos, tipo=tipo, fecha=fecha, horas=horas, cerrado=horario_del(fecha) is None,
        mis_turnos=turnos_recordados(),
        dias=[(d, etiqueta_dia(d, hoy)) for d in dias],
    )

def leer_pedido(datos):
    """Valida tipo, fecha y hora. Devuelve (tipo, fecha, hora, canchas_libres) o None."""
    try:
        fecha = date.fromisoformat(datos.get("fecha", ""))
        hora = time.fromisoformat(datos.get("hora", ""))
    except ValueError:
        return None
    tipo_id = datos.get("tipo_id", type=int)
    tipo = buscar_propio(TipoCancha, tipo_id)
    if tipo is None:
        return None
    canchas_libres = libres_por_tipo(tipo.id, fecha).get(hora)
    if not canchas_libres:
        return None
    return tipo, fecha, hora, canchas_libres

def leer_datos(form):
    """(nombre, telefono) limpios, o None (y deja el mensaje de error)."""
    nombre = limpiar_nombre(form.get("nombre", ""))
    telefono = limpiar_telefono(form.get("telefono", ""))
    if nombre is None:
        flash("Escribí tu nombre con letras (2 a 40).")
    elif telefono is None:
        flash("Celular inválido: código de área + número, sin 0 ni 15. Ej: 2644123456")
    else:
        return nombre, telefono
    return None


def turno_previo(args):
    """Reserva pendiente hecha desde el mismo navegador para ese horario."""
    codigo = session.get("ultima_reserva")
    if not codigo:
        return None
    turno = db.session.scalar(db.select(Turno).where(Turno.codigo_reserva == codigo))
    if (turno is None
            or turno.estado == EstadoTurno.CANCELADO
            or turno.fecha.isoformat() != args.get("fecha")
            or turno.hora_inicio.strftime("%H:%M") != args.get("hora")
            or db.session.get(Cancha, turno.cancha_id).tipo_id != args.get("tipo_id", type=int)):
        return None
    return turno

@bp.route("/<slug>/nuevo", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def nuevo():
    previo = turno_previo(request.args)
    if previo:
        datos = leer_datos(request.form) if request.method == "POST" else None
        if datos and previo.estado == EstadoTurno.PENDIENTE_SENA:
            previo.nombre_cliente, previo.telefono_cliente = datos
            db.session.commit()
            flash("Ya tenías este turno apartado: actualizamos tus datos.", "ok")
        elif request.method == "GET":
            flash("Ya tenés este turno apartado. Si te equivocaste en algún dato, corregilo acá abajo.")
        return redirect(url_for("reservas.confirmado", codigo=previo.codigo_reserva))
    pedido = leer_pedido(request.args)
    if pedido is None:
        flash("Ese turno no está disponible. Elegí otro.")
        return redirect(url_for("reservas.elegir"))
    tipo, fecha, hora, canchas_libres = pedido

    if request.method == "POST":
        datos = leer_datos(request.form)
        if datos is None:
            pass                                   # el mensaje ya quedó en flash
        elif pendientes_de(datos[1]) >= MAX_PENDIENTES:
            flash("Ya tenés reservas sin señar. Señá o cancelá una antes de pedir otra.")
        else:
            nombre, telefono = datos
            plazo_sena = Complejo.actual().plazo_sena
            for cancha_id in canchas_libres:
                turno = Turno(
                    cancha_id=cancha_id, fecha=fecha, hora_inicio=hora,
                    nombre_cliente=nombre, telefono_cliente=telefono,
                    codigo_reserva=generar_codigo(),
                    precio=tipo.precio_para(fecha, hora), monto_sena=tipo.monto_sena,
                    plazo_sena=plazo_sena,
                )
                db.session.add(turno)
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()  # otra reserva la ocupó antes: se prueba la siguiente
                else:
                    recordar_reserva(turno.codigo_reserva)
                    return redirect(url_for("reservas.confirmado", codigo=turno.codigo_reserva))
            flash("Alguien reservó ese horario recién. Elegí otro.")
            return redirect(url_for("reservas.elegir"))
    return render_template("reservas/nuevo.html", tipo=tipo, fecha=fecha, hora=hora,
                           dia=DIAS[fecha.weekday()], precio=tipo.precio_para(fecha, hora),
                           precio_normal=tipo.precio_normal(hora))


@bp.route("/<slug>/datos")
def datos():
    """Para qué se usan el nombre y el celular del jugador, y quién los guarda."""
    return render_template("reservas/datos.html")


@bp.route("/reservar/confirmado/<codigo>")
def confirmado(codigo):
    turno = db.first_or_404(db.select(Turno).where(Turno.codigo_reserva == codigo))
    # MP agrega payment_id a la dirección cuando el cliente vuelve de pagar
    estado_mp = confirmar_pago(turno, request.args.get("payment_id", type=int))
    recien_senado = estado_mp == "processed" or request.args.get("ok") == "1"
    cancha = db.session.get(Cancha, turno.cancha_id)
    return render_template("reservas/confirmado.html", turno=turno, cancha=cancha, recien_senado=recien_senado, estado_mp=estado_mp,
                           dia=DIAS[turno.fecha.weekday()],
                           cobra_online=db.session.get(CuentaMP, cancha.complejo_id) is not None,
                           motivo_no_mover=motivo_no_mover(turno),
                           horas_mover=Complejo.actual().horas_mover,
                           quedan=Complejo.actual().veces_mover - turno.veces_movido)

def motivo_no_mover(turno):
    """Por qué el cliente no puede mover este turno, o None si puede.

    Se mueve con la seña paga, las veces y hasta la hora que fijó el complejo.
    """
    horas, veces = Complejo.actual().horas_mover, Complejo.actual().veces_mover
    if turno_empezado(turno.fecha, turno.hora_inicio):
        return "Este turno ya empezó: no se puede mover."
    if turno.estado not in MOVIBLES:
        return "Este turno no tiene la seña paga: para moverlo, comunicate con el complejo."
    if veces == 0:
        return "Para cambiar tu turno, comunicate con el complejo."
    if turno.veces_movido >= veces:
        cuantas = "una vez" if turno.veces_movido == 1 else f"{turno.veces_movido} veces"
        return f"Este turno ya lo moviste {cuantas}. Para volver a cambiarlo, comunicate con el complejo."
    if not faltan_horas(horas, turno.fecha, turno.hora_inicio):
        plazo = "1 hora" if horas == 1 else f"{horas} horas"
        return f"Los turnos se mueven hasta {plazo} antes. Para cambiar este, comunicate con el complejo."
    return None


@bp.route("/reservar/mover/<codigo>", methods=["GET", "POST"])
def mover(codigo):
    """El cliente pasa su turno a otro horario y conserva la seña."""
    turno = db.first_or_404(db.select(Turno).where(Turno.codigo_reserva == codigo))
    motivo = motivo_no_mover(turno)
    if motivo:
        flash(motivo)
        return redirect(url_for("reservas.confirmado", codigo=codigo))

    hoy = ahora_local().date()
    dias = [hoy + timedelta(days=i) for i in range(Complejo.actual().dias_reserva)]
    fecha = leer_fecha(request.values.get("fecha", ""), turno.fecha)
    if fecha not in dias:
        fecha = hoy

    if request.method == "POST":
        hora = leer_hora(request.form.get("hora", ""))
        if hora and mover_turno(turno, fecha, hora, por_cliente=True):
            flash("¡Listo! Movimos tu turno y tu seña sigue valiendo.", "ok")
            return redirect(url_for("reservas.confirmado", codigo=codigo))
        flash("Ese horario no está disponible. Elegí otro.")
        return redirect(url_for("reservas.mover", codigo=codigo, fecha=fecha))

    horas = [(h, precio_al_mover(turno, fecha, h)) for h in horas_para_mover(turno, fecha)]
    return render_template("mover.html", turno=turno, fecha=fecha, horas=horas,
                           cancha=db.session.get(Cancha, turno.cancha_id),
                           dias=[(d, etiqueta_dia(d, hoy)) for d in dias])


@bp.route("/reservar/corregir/<codigo>", methods=["POST"])
def corregir(codigo):
    turno = db.first_or_404(db.select(Turno).where(Turno.codigo_reserva == codigo))
    if turno.estado == EstadoTurno.PENDIENTE_SENA:
        datos = leer_datos(request.form)
        if datos:
            turno.nombre_cliente, turno.telefono_cliente = datos
            db.session.commit()
            flash("Listo, corregimos tus datos.", "ok")
    return redirect(url_for("reservas.confirmado", codigo=codigo))

@bp.route("/reservar/estado/<codigo>")
def estado(codigo):
    """Estado del turno; el ticket lo consulta cada 15 s."""
    cancelar_vencidos()
    turno = db.first_or_404(db.select(Turno).where(Turno.codigo_reserva == codigo))
    confirmar_pago(turno)
    return {"estado": turno.estado.name}

@bp.route("/reservar/pagar/<codigo>")
def pagar(codigo):
    turno = db.first_or_404(db.select(Turno).where(Turno.codigo_reserva == codigo))
    confirmar_pago(turno)          # por si ya pagó y todavía no llegó el webhook
    if turno.estado != EstadoTurno.PENDIENTE_SENA:
        flash("Esta reserva ya no está pendiente de seña.")
        return redirect(url_for("reservas.confirmado", codigo=codigo))
    sdk = sdk_del_turno(turno)
    link = sdk and link_vigente(sdk, turno)   # reutiliza el link sin pagar, si existe
    if sdk and not link:
        cancha = db.session.get(Cancha, turno.cancha_id)
        try:
            turno.mp_order_id, link = crear_link_pago(sdk, turno, cancha, turno.monto_sena)
        except RuntimeError:                  # p. ej., el dueño le quitó el permiso a la app
            current_app.logger.exception("No se pudo crear el link de pago")
        else:
            db.session.commit()
    if not link:
        flash("No pudimos abrir Mercado Pago. Coordiná la seña con el complejo.")
        return redirect(url_for("reservas.confirmado", codigo=codigo))
    return redirect(link)
