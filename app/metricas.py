from collections import Counter
from datetime import date, timedelta
 
from flask import Blueprint, render_template, request, send_file
from flask_login import login_required
from sqlalchemy import func
from sqlalchemy.orm import joinedload
from werkzeug.utils import secure_filename
 
from app import db
from app.disponibilidad import cancelar_vencidos
from app.horarios import DIAS
from app.informes import armar_excel, armar_pdf
from app.models import Cancha, Complejo, DiaEspecial, EstadoTurno, HorarioAtencion, TipoCancha, Turno
from app.propios import es_propio, propios
from app.tiempo import ahora_local
from app.validaciones import orden_natural
 
bp = Blueprint("metricas", __name__, url_prefix="/admin/metricas")
 
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
         "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
 
 
def leer_mes(texto):
    """'2026-12' -> date(2026, 12, 1). Si es inválido, el mes actual."""
    try:
        anio, mes = texto.split("-")
        return date(int(anio), int(mes), 1)
    except (ValueError, AttributeError):
        return ahora_local().date().replace(day=1)
 
 
def mes_siguiente(primero):
    """Primer día del mes siguiente (el día 28 + 4 siempre cae en ese mes)."""
    return (primero.replace(day=28) + timedelta(days=4)).replace(day=1)
 
 
def horas_abiertas(desde, hasta):
    """{(día de la semana, hora): cuántas veces abrió}, contando los días especiales."""
    horarios = {h.dia_semana: h for h in db.session.scalars(propios(HorarioAtencion))}
    especiales = {e.fecha: e for e in db.session.scalars(
        propios(DiaEspecial).where(DiaEspecial.fecha >= desde, DiaEspecial.fecha < hasta))}
    abiertas = Counter()
    dia = desde
    while dia < hasta:
        horario = especiales.get(dia) or horarios.get(dia.weekday())
        if horario and horario.hora_apertura is not None:   # None: cerrado por día especial
            for h in range(horario.hora_apertura, horario.hora_cierre):
                abiertas[dia.weekday(), h] += 1
        dia += timedelta(days=1)
    return abiertas
 
 
def calcular():
    """Las métricas del mes y el tipo que vienen en la dirección (?mes=2026-12&tipo_id=1).

    Las usan la página, el Excel y el PDF: así los tres muestran siempre los mismos números.
    """
    cancelar_vencidos()
    desde = leer_mes(request.args.get("mes"))
    hasta = mes_siguiente(desde)
    abiertas = horas_abiertas(desde, hasta)
 
    # Tipos con alguna cancha activa. tipo = None: todos
    tipos = db.session.scalars(
        db.select(TipoCancha)
        .where(es_propio(TipoCancha), TipoCancha.id.in_(db.select(Cancha.tipo_id).where(Cancha.activa)))
        .order_by(TipoCancha.nombre)).all()
    tipo_id = request.args.get("tipo_id", type=int)
    tipo = next((t for t in tipos if t.id == tipo_id), None)
 
    # Filtros comunes a todas las consultas
    del_mes = (Turno.fecha >= desde, Turno.fecha < hasta)
    activo = Turno.estado != EstadoTurno.CANCELADO
    if tipo:
        de_tipo = Turno.cancha_id.in_(db.select(Cancha.id).where(Cancha.tipo_id == tipo.id))
        cancha_de_tipo = Cancha.tipo_id == tipo.id
    else:
        de_tipo = es_propio(Turno)          # todo el complejo
        cancha_de_tipo = es_propio(Cancha)
 
    # 1) Ingresos por turnos del mes (incluye los cancelados después de pagar)
    cobrado = db.session.scalar(
        db.select(func.coalesce(func.sum(Turno.monto_pagado), 0)).where(*del_mes, de_tipo))
 
    # 2) Saldo pendiente de los turnos vigentes
    por_cobrar = db.session.scalar(
        db.select(func.coalesce(func.sum(Turno.precio - Turno.monto_pagado), 0))
        .where(*del_mes, activo, de_tipo))
 
    # 3) Ocupación: turnos tomados / (horas abiertas x canchas activas)
    tomados = db.session.scalar(
        db.select(func.count()).select_from(Turno).where(*del_mes, activo, de_tipo))
    canchas = db.session.scalar(
        db.select(func.count()).select_from(Cancha).where(Cancha.activa, cancha_de_tipo))
    horas = sum(abiertas.values())
    capacidad = horas * canchas
    ocupacion = round(tomados * 100 / capacidad) if capacidad else 0
 
    # 4) Cancelados agrupados por motivo: {"vencido": 3, "admin": 1, None: 2}
    cancelados = dict(db.session.execute(
        db.select(Turno.motivo_cancelacion, func.count())
        .where(*del_mes, de_tipo, Turno.estado == EstadoTurno.CANCELADO)
        .group_by(Turno.motivo_cancelacion)).all())
 
    # 5) Turnos tomados por cancha (outerjoin: las canchas sin turnos salen con 0)
    filas = db.session.execute(
        db.select(Cancha.nombre, func.count(Turno.id))
        .outerjoin(Turno, (Turno.cancha_id == Cancha.id) & del_mes[0] & del_mes[1] & activo)
        .where(Cancha.activa, cancha_de_tipo)
        .group_by(Cancha.id, Cancha.nombre)).all()
    filas = sorted(filas, key=lambda fila: orden_natural(fila[0]))
    por_cancha = [(nombre, n, round(n * 100 / horas) if horas else 0) for nombre, n in filas]
 
    # 6) Turnos por día de la semana y hora
    dia_sem = func.extract("isodow", Turno.fecha)      # 1 = lunes ... 7 = domingo
    hora = func.extract("hour", Turno.hora_inicio)
    conteo = {(int(d) - 1, int(h)): n for d, h, n in db.session.execute(
        db.select(dia_sem, hora, func.count())
        .where(*del_mes, activo, de_tipo)
        .group_by(dia_sem, hora))}
 
    grilla = []
    if abiertas and canchas:
        horas_del_dia = [h for _, h in abiertas]
        for h in range(min(horas_del_dia), max(horas_del_dia) + 1):
            fila = []
            for d in range(7):
                if abiertas[d, h]:
                    fila.append(round(conteo.get((d, h), 0) * 100 / (abiertas[d, h] * canchas)))
                else:
                    fila.append(None)   # cerrado a esa hora
            grilla.append((h, fila))
 
    # 7) Top 10 clientes del mes, agrupados por teléfono
    clientes = db.session.execute(
        db.select(
            func.max(Turno.nombre_cliente),     # el nombre de cualquiera de sus turnos
            Turno.telefono_cliente,
            func.count(),
            func.sum(Turno.monto_pagado),
        )
        .where(*del_mes, activo, de_tipo, Turno.telefono_cliente != "")
        .group_by(Turno.telefono_cliente)
        .order_by(func.count().desc(), func.sum(Turno.monto_pagado).desc())
        .limit(10)).all()
 
    return dict(
        desde=desde, hasta=hasta,
        mes=desde.strftime("%Y-%m"),
        titulo_mes=f"{MESES[desde.month - 1]} {desde.year}",
        anterior=(desde - timedelta(days=1)).strftime("%Y-%m"),
        siguiente=hasta.strftime("%Y-%m"),
        tipos=tipos, tipo=tipo,
        cobrado=cobrado, por_cobrar=por_cobrar,
        tomados=tomados, capacidad=capacidad, ocupacion=ocupacion,
        vencidos=cancelados.get("vencido", 0),
        otros_cancelados=sum(cancelados.values()) - cancelados.get("vencido", 0),
        por_cancha=por_cancha, grilla=grilla, dias=DIAS, clientes=clientes,
    )


def turnos_del_mes(datos):
    """[(turno, cancha)] del mes, también los cancelados, para la planilla."""
    consulta = (db.select(Turno, Cancha).join(Cancha, Turno.cancha_id == Cancha.id)
                .options(joinedload(Cancha.tipo))
                .where(es_propio(Cancha),
                       Turno.fecha >= datos["desde"], Turno.fecha < datos["hasta"]))
    if datos["tipo"]:
        consulta = consulta.where(Cancha.tipo_id == datos["tipo"].id)
    return sorted(db.session.execute(consulta).all(), key=lambda fila: (
        fila.Turno.fecha, fila.Turno.hora_inicio, orden_natural(fila.Cancha.nombre), fila.Turno.id))


def descargar(archivo, datos, extension):
    """Manda el archivo con un nombre como metricas-complejo-demo-2026-12-futbol-5.pdf"""
    partes = ["metricas", Complejo.actual().slug, datos["mes"]]
    if datos["tipo"]:
        partes.append(datos["tipo"].nombre)
    nombre = secure_filename(" ".join(partes)).replace("_", "-").lower()
    return send_file(archivo, as_attachment=True, download_name=f"{nombre}.{extension}")


@bp.route("/")
@login_required
def ver():
    return render_template("metricas/ver.html", **calcular())


@bp.route("/excel")
@login_required
def excel():
    datos = calcular()
    archivo = armar_excel(datos, turnos_del_mes(datos), Complejo.actual().nombre)
    return descargar(archivo, datos, "xlsx")


@bp.route("/pdf")
@login_required
def pdf():
    datos = calcular()
    return descargar(armar_pdf(datos, Complejo.actual().nombre), datos, "pdf")
