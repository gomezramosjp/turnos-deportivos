from datetime import time, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import db
from app.codigos import generar_codigo
from app.models import Complejo, DiaEspecial, EstadoTurno, HorarioAtencion, Turno, TurnoFijo, Cancha
from app.propios import propios
from app.tiempo import ahora_local, turno_empezado


def dias_fijos():
    """Para cuántos días se generan los fijos: uno más que los que ve el cliente."""
    return Complejo.actual().dias_reserva + 1


def lunes_de(fecha):
    """El lunes de esa semana. Dos fechas son de la misma semana si comparten el lunes."""
    return fecha - timedelta(days=fecha.weekday())


def horario_del(fecha, complejo_id=None):
    """El horario de esa fecha (con hora_apertura y hora_cierre), o None si está cerrado.

    Un día especial (feriado, asueto) le gana al horario de la semana.
    """
    complejo_id = complejo_id or Complejo.actual().id
    especial = db.session.scalar(select(DiaEspecial).filter_by(complejo_id=complejo_id, fecha=fecha))
    if especial:
        return None if especial.cerrado else especial
    return db.session.scalar(select(HorarioAtencion).filter_by(
        complejo_id=complejo_id, dia_semana=fecha.weekday()))


def suspendido(fecha, hora):
    """True si un día especial deja afuera ese turno."""
    especial = db.session.scalar(propios(DiaEspecial).filter_by(fecha=fecha))
    return especial is not None and (
        especial.cerrado or not especial.hora_apertura <= hora.hour < especial.hora_cierre)


def horas_disponibles(cancha_id, fecha, ahora=None):
    """Horas (time) libres para reservar esa cancha ese día."""
    if ahora is None:
        ahora = ahora_local()
    cancelar_vencidos(ahora)

    horario = horario_del(fecha, db.session.get(Cancha, cancha_id).complejo_id)
    if horario is None:
        return []  # el complejo está cerrado

    ocupadas = set(db.session.scalars(
        select(Turno.hora_inicio).where(
            Turno.cancha_id == cancha_id,
            Turno.fecha == fecha,
            Turno.estado != EstadoTurno.CANCELADO,
        )
    ))

    libres = []
    for h in range(horario.hora_apertura, horario.hora_cierre):
        hora = time(h)
        if hora in ocupadas or turno_empezado(fecha, hora, ahora):
            continue
        libres.append(hora)
    return libres

def cancelar_vencidos(ahora=None):
    """Cancela los turnos pendientes de seña que pasaron el plazo."""
    if ahora is None:
        ahora = ahora_local()
    db.session.execute(
        update(Turno)
        .where(
            Turno.estado == EstadoTurno.PENDIENTE_SENA,
            # cada turno guarda su plazo: make_interval(años, meses, semanas, días, horas, minutos)
            Turno.creado_en + func.make_interval(0, 0, 0, 0, 0, Turno.plazo_sena) < ahora,
        )
        .values(estado=EstadoTurno.CANCELADO, cancelado_en=ahora,
            motivo_cancelacion="vencido")    
    )
    db.session.commit()

def libres_por_tipo(tipo_id, fecha, ahora=None):
    """{hora: [ids de canchas libres]} para las canchas activas de ese tipo."""
    generar_fijos(ahora, fecha)
    canchas = db.session.scalars(
        select(Cancha.id)
        .where(Cancha.tipo_id == tipo_id, Cancha.activa)
        .order_by(Cancha.nombre)
    ).all()
    libres = {}
    for cancha_id in canchas:
        for hora in horas_disponibles(cancha_id, fecha, ahora):
            libres.setdefault(hora, []).append(cancha_id)
    return dict(sorted(libres.items()))


def generar_fijos(ahora=None, fecha=None):
    """Crea los turnos de los fijos del complejo: los de esa fecha o, sin fecha, los de los próximos días."""
    if ahora is None:
        ahora = ahora_local()
    if fecha:
        fechas = [fecha]
    else:
        fechas = [ahora.date() + timedelta(days=dias) for dias in range(dias_fijos())]
    fijos = db.session.scalars(propios(TurnoFijo).where(TurnoFijo.activo)).all()
    for fecha in fechas:
        for fijo in fijos:
            if not fijo.toca_el(fecha) or turno_empezado(fecha, fijo.hora_inicio, ahora):
                continue
            if suspendido(fecha, fijo.hora_inicio):
                continue
            # Uno por semana: si el fijo cambió de día, no se repite en la semana que ya tenía
            lunes = lunes_de(fecha)
            ya_tuvo = db.session.scalar(select(Turno.id).where(
                Turno.turno_fijo_id == fijo.id,
                Turno.fecha.between(lunes, lunes + timedelta(days=6)),
            ).limit(1))
            if not ya_tuvo:
                crear_turno_fijo(fijo, fecha)


def crear_turno_fijo(fijo, fecha):
    """Asigna la primera cancha libre de su tipo. False si están todas ocupadas."""
    canchas = db.session.scalars(
        select(Cancha.id)
        .where(Cancha.tipo_id == fijo.tipo_id, Cancha.activa)
        .order_by(Cancha.nombre)
    ).all()
    for cancha_id in canchas:
        db.session.add(Turno(
            cancha_id=cancha_id, fecha=fecha, hora_inicio=fijo.hora_inicio,
            nombre_cliente=fijo.nombre_cliente,
            telefono_cliente=fijo.telefono_cliente,
            codigo_reserva=generar_codigo(),
            precio=fijo.tipo.precio_para(fecha, fijo.hora_inicio),
            monto_sena=fijo.tipo.monto_sena, monto_pagado=0,
            estado=EstadoTurno.CONFIRMADO, turno_fijo_id=fijo.id,
        ))
        try:
            db.session.commit()
            return True
        except IntegrityError:
            db.session.rollback()   # cancha ocupada: se prueba la siguiente
    return False
