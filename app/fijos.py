from datetime import date, time, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app import db
from app.disponibilidad import dias_fijos, generar_fijos, lunes_de, suspendido
from app.horarios import DIAS
from app.models import Cancha, EstadoTurno, HorarioAtencion, TipoCancha, Turno, TurnoFijo
from app.mover import mover_turno_fijo
from app.propios import buscar_propio, propio_o_404, propios
from app.tiempo import ahora_local, turno_empezado
from app.validaciones import limpiar_nombre, limpiar_telefono

bp = Blueprint("fijos", __name__, url_prefix="/admin/fijos")


@bp.route("/")
@login_required
def listar():
    fijos = db.session.scalars(
        propios(TurnoFijo).where(TurnoFijo.activo)
        .order_by(TurnoFijo.dia_semana, TurnoFijo.hora_inicio)
    ).all()
    return render_template("fijos/listado.html", fijos=fijos, dias=DIAS)


def leer_fijo(form):
    """Datos del form listos para un TurnoFijo, o None (y deja el mensaje de error)."""
    tipo = buscar_propio(TipoCancha, form.get("tipo_id", type=int))
    dia = form.get("dia_semana", type=int)
    hora = form.get("hora", type=int)
    nombre = limpiar_nombre(form.get("nombre", ""))
    tel_texto = form.get("telefono", "").strip()
    telefono = limpiar_telefono(tel_texto) if tel_texto else ""   # opcional
    try:
        desde = date.fromisoformat(form.get("desde", ""))
        hasta = date.fromisoformat(form["hasta"]) if form.get("hasta") else None
    except ValueError:
        desde = None

    if tipo is None or dia not in range(7) or hora is None or desde is None:
        flash("Revisá tipo de cancha, día, hora y fechas.")
        return None
    horario = db.session.scalar(
        propios(HorarioAtencion).where(HorarioAtencion.dia_semana == dia)
    )
    if horario is None or not horario.hora_apertura <= hora < horario.hora_cierre:
        flash(f"El {DIAS[dia]} a las {hora} el complejo está cerrado.")
        return None
    if hasta and hasta < desde:
        flash("La fecha de fin no puede ser antes del inicio.")
        return None
    if nombre is None:
        flash("Escribí el nombre con letras (2 a 40).")
        return None
    if telefono is None:
        flash("Teléfono inválido (10 dígitos, ej 2644123456) o dejalo vacío.")
        return None
    return {"tipo_id": tipo.id, "dia_semana": dia, "hora_inicio": time(hora),
            "nombre_cliente": nombre, "telefono_cliente": telefono,
            "desde": desde, "hasta": hasta}


def tipos_para_elegir(fijo=None):
    """Tipos con alguna cancha activa, más el que ya tiene el fijo."""
    opciones = TipoCancha.id.in_(db.select(Cancha.tipo_id).where(Cancha.activa))
    if fijo:
        opciones = opciones | (TipoCancha.id == fijo.tipo_id)
    return db.session.scalars(
        propios(TipoCancha).where(opciones).order_by(TipoCancha.nombre)
    ).all()


def turnos_futuros(fijo):
    """Turnos del fijo sin cancelar que todavía no empezaron."""
    ahora = ahora_local()
    turnos = db.session.scalars(
        db.select(Turno).where(
            Turno.turno_fijo_id == fijo.id,
            Turno.fecha >= ahora.date(),
            Turno.estado != EstadoTurno.CANCELADO,
        ).order_by(Turno.fecha)
    ).all()
    return [t for t in turnos if not turno_empezado(t.fecha, t.hora_inicio, ahora)]


def fechas_salteadas(fijo):
    """Próximas fechas del turno fijo sin cancha disponible."""
    ahora = ahora_local()
    con_turno = {lunes_de(fecha) for fecha in db.session.scalars(
        db.select(Turno.fecha).where(Turno.turno_fijo_id == fijo.id)
    )}
    salteadas = []
    for dias in range(dias_fijos()):
        fecha = ahora.date() + timedelta(days=dias)
        if (fijo.toca_el(fecha) and lunes_de(fecha) not in con_turno
                and not turno_empezado(fecha, fijo.hora_inicio, ahora)
                and not suspendido(fecha, fijo.hora_inicio)):
            salteadas.append(fecha)
    return salteadas


def avisar_salteadas(fijo):
    for fecha in fechas_salteadas(fijo):
        flash(f"Ojo: el {fecha:%d/%m} no quedaba ninguna cancha libre, esa semana no se reservó.")


def actualizar_turnos(fijo, cambio_horario):
    """Lleva los turnos ya creados a los datos nuevos del fijo, sin perder lo pagado."""
    ahora = ahora_local()
    for turno in turnos_futuros(fijo):
        turno.nombre_cliente = fijo.nombre_cliente
        turno.telefono_cliente = fijo.telefono_cliente
        db.session.commit()

        vieja = turno.fecha
        nueva = vieja
        if cambio_horario:
            nueva = lunes_de(vieja) + timedelta(days=fijo.dia_semana)
            if turno_empezado(nueva, fijo.hora_inicio, ahora):
                flash(f"El turno del {vieja:%d/%m} queda como estaba: "
                      "esta semana el horario nuevo ya pasó.")
                continue

        if not fijo.toca_el(nueva):   # quedó fuera de las fechas desde/hasta
            if turno.monto_pagado:
                flash(f"Ojo: el {vieja:%d/%m} queda fuera de las fechas, pero ya tiene un pago. "
                      "Si no se juega, cancelalo desde la agenda.")
            else:
                turno.estado = EstadoTurno.CANCELADO
                turno.cancelado_en = ahora
                turno.motivo_cancelacion = "admin"
                turno.turno_fijo_id = None   # si se vuelven a ampliar las fechas, se crea otro
                db.session.commit()
        elif cambio_horario and not mover_turno_fijo(turno, fijo, nueva):
            motivo = "está cerrado" if suspendido(nueva, fijo.hora_inicio) else "no hay cancha libre"
            flash(f"Ojo: el {nueva:%d/%m} {motivo} a las {fijo.hora_inicio:%H:%M}. "
                  f"Esa semana queda el turno del {vieja:%d/%m} como estaba.")


@bp.route("/nuevo", methods=["GET", "POST"])
@login_required
def nuevo():
    if request.method == "POST":
        datos = leer_fijo(request.form)
        if datos:
            fijo = TurnoFijo(**datos)
            db.session.add(fijo)
            db.session.commit()
            generar_fijos()
            avisar_salteadas(fijo)
            flash(f"Fijo de {fijo.nombre_cliente} guardado.", "ok")
            return redirect(url_for("fijos.listar"))
    return render_template("fijos/form.html", tipos=tipos_para_elegir(), dias=DIAS,
                           valores=request.form or {"desde": ahora_local().date().isoformat()})


@bp.route("/<int:fijo_id>/editar", methods=["GET", "POST"])
@login_required
def editar(fijo_id):
    fijo = propio_o_404(TurnoFijo, fijo_id)
    if not fijo.activo:
        flash("Ese fijo ya está dado de baja.")
        return redirect(url_for("fijos.listar"))
    if request.method == "POST":
        datos = leer_fijo(request.form)
        if datos:
            cambio_horario = any(getattr(fijo, campo) != datos[campo]
                                 for campo in ("tipo_id", "dia_semana", "hora_inicio"))
            for campo, valor in datos.items():
                setattr(fijo, campo, valor)
            db.session.commit()
            actualizar_turnos(fijo, cambio_horario)
            generar_fijos()   # completa las semanas que falten
            avisar_salteadas(fijo)
            mensaje = f"Fijo de {fijo.nombre_cliente} actualizado."
            proximos = turnos_futuros(fijo)
            if proximos:
                t = proximos[0]
                mensaje += (f" Próximo turno: {DIAS[t.fecha.weekday()].lower()} {t.fecha:%d/%m}"
                            f" a las {t.hora_inicio:%H:%M}.")
            flash(mensaje)
            return redirect(url_for("fijos.listar"))
    valores = request.form or {
        "dia_semana": str(fijo.dia_semana), "hora": fijo.hora_inicio.hour,
        "tipo_id": str(fijo.tipo_id), "nombre": fijo.nombre_cliente,
        "telefono": fijo.telefono_cliente, "desde": fijo.desde.isoformat(),
        "hasta": fijo.hasta.isoformat() if fijo.hasta else "",
    }
    return render_template("fijos/form.html", fijo=fijo, valores=valores,
                           tipos=tipos_para_elegir(fijo), dias=DIAS)


@bp.route("/<int:fijo_id>/baja", methods=["POST"])
@login_required
def baja(fijo_id):
    """Da de baja el turno fijo y libera los turnos sin pagar."""
    fijo = propio_o_404(TurnoFijo, fijo_id)
    ahora = ahora_local()
    fijo.activo = False
    fijo.hasta = ahora.date()
    futuros = db.session.scalars(db.select(Turno).where(
        Turno.turno_fijo_id == fijo.id,
        Turno.fecha >= ahora.date(),
        Turno.estado == EstadoTurno.CONFIRMADO,
    ))
    for turno in futuros:
        if not turno_empezado(turno.fecha, turno.hora_inicio, ahora):
            turno.estado = EstadoTurno.CANCELADO
            turno.cancelado_en = ahora
            turno.motivo_cancelacion = "admin"
    db.session.commit()
    flash(f"Fijo de {fijo.nombre_cliente} dado de baja. "
          "Si alguna semana ya estaba señada o pagada, cancelala desde la agenda.", "ok")
    return redirect(url_for("fijos.listar"))
