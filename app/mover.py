from datetime import date, time

from sqlalchemy.exc import IntegrityError

from app import db
from app.disponibilidad import libres_por_tipo, suspendido
from app.models import Cancha, EstadoTurno


def horas_para_mover(turno, fecha):
    """{hora: [ids de canchas libres]} adonde se puede pasar el turno ese día."""
    if turno.turno_fijo_id and fecha != turno.fecha:
        return {}   # si cambia de día, generar_fijos crearía otro en la fecha original
    tipo_id = db.session.get(Cancha, turno.cancha_id).tipo_id
    libres = libres_por_tipo(tipo_id, fecha)
    if fecha == turno.fecha:
        libres.pop(turno.hora_inicio, None)   # el horario que ya tiene
    return libres


def precio_al_mover(turno, fecha, hora):
    """Precio en el horario nuevo; nunca menos de lo que ya pagó (no hay devolución)."""
    tipo = db.session.get(Cancha, turno.cancha_id).tipo
    return max(tipo.precio_para(fecha, hora), turno.monto_pagado, turno.monto_sena)


def mover_turno(turno, fecha, hora, por_cliente=False):
    """Cambia fecha y hora sin perder lo pagado. False si el horario no está libre."""
    canchas = horas_para_mover(turno, fecha).get(hora, [])
    if turno.estado == EstadoTurno.CANCELADO:
        return False   # pudo vencer recién, al calcular los horarios
    # Primero la cancha que ya tenía; si está ocupada, las otras del mismo tipo
    for cancha_id in sorted(canchas, key=lambda c: c != turno.cancha_id):
        turno.precio = precio_al_mover(turno, fecha, hora)
        turno.cancha_id, turno.fecha, turno.hora_inicio = cancha_id, fecha, hora
        if por_cliente:
            turno.movido_por_cliente = True
        if turno.monto_pagado:
            turno.registrar_pago(0)   # no suma nada: recalcula Señado o Pagado
        try:
            db.session.commit()
            return True
        except IntegrityError:
            db.session.rollback()   # la ocuparon antes: se prueba la siguiente
    return False


def mover_turno_fijo(turno, fijo, fecha):
    """Pasa un turno a la hora y el tipo de su fijo, en esa fecha. False si no hay cancha o está cerrado."""
    if suspendido(fecha, fijo.hora_inicio):
        return False
    canchas = db.session.scalars(
        db.select(Cancha.id)
        .where(Cancha.tipo_id == fijo.tipo_id, Cancha.activa)
        .order_by(Cancha.nombre)
    ).all()
    for cancha_id in sorted(canchas, key=lambda c: c != turno.cancha_id):
        if not turno.monto_pagado:
            turno.monto_sena = fijo.tipo.monto_sena   # si ya pagó, queda la seña que tenía
        turno.precio = max(fijo.tipo.precio_para(fecha, fijo.hora_inicio),
                           turno.monto_pagado, turno.monto_sena)
        turno.cancha_id, turno.fecha, turno.hora_inicio = cancha_id, fecha, fijo.hora_inicio
        if turno.monto_pagado:
            turno.registrar_pago(0)   # recalcula Señado o Pagado
        try:
            db.session.commit()
            return True
        except IntegrityError:
            db.session.rollback()   # ocupada: se prueba la siguiente
    return False


def leer_fecha(texto, por_defecto):
    """La fecha del texto o, si no es válida, la fecha por defecto."""
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return por_defecto


def leer_hora(texto):
    """La hora del texto ('22:00') o None."""
    try:
        return time.fromisoformat(texto)
    except ValueError:
        return None
