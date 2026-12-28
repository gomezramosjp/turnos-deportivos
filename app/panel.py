"""Los datos que muestra el panel: el día de hoy y los dibujos de cada módulo."""
from datetime import time, timedelta

import segno
from flask import url_for
from markupsafe import Markup
from sqlalchemy import func

from app import db
from app.disponibilidad import cancelar_vencidos, generar_fijos, horario_del
from app.horarios import DIAS
from app.metricas import MESES
from app.models import Cancha, EstadoTurno, Turno
from app.propios import es_propio, propios
from app.tiempo import ahora_local
from app.validaciones import orden_natural


def resumen():
    """Diccionario con todo lo que necesita panel.html."""
    cancelar_vencidos()   # para no contar reservas que ya vencieron
    generar_fijos()       # ni olvidar los fijos de hoy
    ahora = ahora_local()
    hoy = ahora.date()

    # {(cancha, hora)} ocupadas hoy: buscar en un conjunto es inmediato
    ocupadas = {(cancha_id, hora.hour) for cancha_id, hora in db.session.execute(
        db.select(Turno.cancha_id, Turno.hora_inicio)
        .where(es_propio(Turno), Turno.estado != EstadoTurno.CANCELADO, Turno.fecha == hoy))}

    # Las activas y, como en la agenda, las de baja que todavía tengan turnos hoy
    visible = db.or_(Cancha.activa, Cancha.id.in_({cancha_id for cancha_id, _ in ocupadas}))
    canchas = sorted(db.session.scalars(propios(Cancha).where(visible)),
                     key=lambda c: orden_natural(c.nombre))
    horario = horario_del(hoy)
    horas = range(horario.hora_apertura, horario.hora_cierre) if horario else []

    # Una sola consulta para los 7 días: hoy y los 6 anteriores
    desde = hoy - timedelta(days=6)
    por_dia = dict(db.session.execute(
        db.select(Turno.fecha, func.count())
        .where(es_propio(Turno), Turno.estado != EstadoTurno.CANCELADO,
               Turno.fecha >= desde, Turno.fecha <= hoy)
        .group_by(Turno.fecha)).all())
    semana = [por_dia.get(desde + timedelta(days=n), 0) for n in range(7)]
    mayor = max(semana) or 1   # la columna más alta; el 1 evita dividir por cero

    codigo = segno.make(url_for("reservas.elegir", _external=True), error="m")
    return dict(
        fecha=f"{DIAS[hoy.weekday()]} {hoy.day} de {MESES[hoy.month - 1].lower()}",
        hora_actual=ahora.hour,
        turnos_hoy=por_dia.get(hoy, 0),
        canchas=canchas, horas=horas, ocupadas=ocupadas,
        columnas=[round(n * 100 / mayor) for n in semana],
        qr=Markup(codigo.svg_inline(border=1, dark="#10330f", light="#fff", omitsize=True)),
    )


def proximos(cuantos=5):
    """Los turnos de hoy que se están jugando o vienen después: [(turno, cancha)], y cuántos más quedan."""
    ahora = ahora_local()
    filas = db.session.execute(
        db.select(Turno, Cancha).join(Cancha, Turno.cancha_id == Cancha.id)
        .where(es_propio(Turno), Turno.estado != EstadoTurno.CANCELADO,
               Turno.fecha == ahora.date(), Turno.hora_inicio >= time(ahora.hour))).all()
    filas.sort(key=lambda fila: (fila.Turno.hora_inicio, orden_natural(fila.Cancha.nombre)))
    return dict(proximos=filas[:cuantos], quedan=len(filas[cuantos:]))
