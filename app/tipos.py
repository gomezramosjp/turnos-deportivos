from datetime import time
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from app import db
from app.horarios import DIAS
from app.models import Complejo, HorarioAtencion, PrecioEspecial, TipoCancha
from app.propios import propio_o_404, propios

bp = Blueprint("tipos", __name__, url_prefix="/admin/tipos")


def leer_form():
    """Lee y valida el form. Devuelve (datos, error)."""
    f = request.form
    try:
        datos = {
            "nombre": f["nombre"].strip(),
            "precio_hora": Decimal(f["precio_hora"]),
            "monto_sena": Decimal(f["monto_sena"]),
            "precio_luz": Decimal(f["precio_luz"]) if f.get("precio_luz") else None,
            "hora_luz": int(f["hora_luz"]) if f.get("hora_luz") else None,
        }
    except (InvalidOperation, ValueError):
        return None, "Precios y hora tienen que ser números."
    precio, sena = datos["precio_hora"], datos["monto_sena"]
    luz, hora = datos["precio_luz"], datos["hora_luz"]
    if not datos["nombre"]:
        return datos, "El nombre es obligatorio."
    if precio <= 0:
        return datos, "El precio tiene que ser mayor a 0."
    if not (0 <= sena <= precio):
        return datos, "La seña tiene que estar entre 0 y el precio."
    if (luz is None) != (hora is None):
        return datos, "Para cobrar con luz cargá el precio y la hora."
    if hora is not None and not (0 <= hora <= 23):
        return datos, "La hora de luz va de 0 a 23."
    if luz is not None and luz < sena:
        return datos, "El precio con luz no puede ser menor que la seña."
    return datos, None


@bp.route("/")
@login_required
def listar():
    tipos = db.session.scalars(propios(TipoCancha).order_by(TipoCancha.nombre)).all()
    return render_template("tipos/listado.html", tipos=tipos, dias=DIAS,
                           especiales=[e for t in tipos for e in t.especiales])


@bp.route("/nuevo", methods=["GET", "POST"])
@login_required
def nuevo():
    if request.method == "POST":
        datos, error = leer_form()
        if error:
            flash(error)
        else:
            db.session.add(TipoCancha(**datos, complejo_id=Complejo.actual().id))
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("Ya existe un tipo con ese nombre.")
            else:
                flash("Tipo creado.", "ok")
                return redirect(url_for("tipos.listar"))
    return render_template("tipos/form.html")


@bp.route("/<int:id>/editar", methods=["GET", "POST"])
@login_required
def editar(id):
    tipo = propio_o_404(TipoCancha, id)
    if request.method == "POST":
        datos, error = leer_form()
        if not error and any(e.precio < datos["monto_sena"] for e in tipo.especiales):
            error = "Hay un precio especial menor que esa seña. Cambialo o quitalo primero."
        if error:
            flash(error)
        else:
            for campo, valor in datos.items():
                setattr(tipo, campo, valor)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("Ya existe un tipo con ese nombre.")
            else:
                flash("Precios actualizados.", "ok")
                return redirect(url_for("tipos.listar"))
    return render_template("tipos/form.html", tipo=tipo)


def turnos_para_elegir(tipo, dia, especial=None):
    """Los turnos de ese día: {hora: precio especial que ya tiene, o None}."""
    horario = db.session.scalar(propios(HorarioAtencion).filter_by(dia_semana=dia))
    turnos = {}
    if horario:
        turnos = {h: None for h in range(horario.hora_apertura, horario.hora_cierre)}
    if especial:   # los suyos van siempre, aunque el horario del complejo haya cambiado
        turnos.update({h: None for h in especial.horas})
    for otro in tipo.especiales:
        if otro is not especial and otro.dia_semana == dia:
            turnos.update({h: otro.precio for h in otro.horas if h in turnos})
    return dict(sorted(turnos.items()))


def en_franjas(horas):
    """Junta las horas seguidas: [15, 16, 18] da [(15, 17), (18, 19)]."""
    franjas = []
    for h in sorted(horas):
        if franjas and franjas[-1][1] == h:
            franjas[-1] = (franjas[-1][0], h + 1)
        else:
            franjas.append((h, h + 1))
    return franjas


def leer_especial(form, tipo, turnos):
    """Lee y valida los turnos marcados y el precio. Devuelve (horas, precio, error)."""
    horas = set(form.getlist("horas", type=int))
    precio = form.get("precio", type=int)
    error = None
    if not horas:
        error = "Marcá al menos un turno."
    elif any(h not in turnos or turnos[h] is not None for h in horas):
        error = "Alguno de esos turnos no se puede elegir. Fijate y probá de nuevo."
    elif precio is None:
        error = "Escribí el precio."
    elif precio <= 0 or precio < tipo.monto_sena:
        error = f"El precio especial no puede ser menor que la seña (${tipo.monto_sena:.0f})."
    else:
        normal = min(tipo.precio_normal(time(h)) for h in horas)
        if precio >= normal:
            error = f"El precio especial tiene que ser menor que el normal (${normal:.0f})."
    return horas, precio, error


def guardar_especial(tipo, dia, horas, precio, especial=None):
    """Una fila por cada grupo de turnos seguidos; al editar, reemplaza la que había."""
    if especial:
        db.session.delete(especial)
    for desde, hasta in en_franjas(horas):
        db.session.add(PrecioEspecial(tipo_id=tipo.id, dia_semana=dia,
                                      hora_desde=desde, hora_hasta=hasta, precio=precio))
    db.session.commit()


@bp.route("/especiales/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_especial():
    tipos = db.session.scalars(propios(TipoCancha).order_by(TipoCancha.nombre)).all()
    abiertos = db.session.scalars(
        propios(HorarioAtencion).order_by(HorarioAtencion.dia_semana)).all()
    if not tipos or not abiertos:
        flash("Primero cargá los tipos de cancha y los horarios del complejo.")
        return redirect(url_for("tipos.listar"))
    dias = [h.dia_semana for h in abiertos]
    # Tipo y día pedidos o, si no existen, los primeros
    tipo_id = request.values.get("tipo_id", type=int)
    tipo = next((t for t in tipos if t.id == tipo_id), tipos[0])
    dia = request.values.get("dia", type=int)
    if dia not in dias:
        dia = dias[0]
    turnos = turnos_para_elegir(tipo, dia)

    if request.method == "POST":
        horas, precio, error = leer_especial(request.form, tipo, turnos)
        if not error:
            guardar_especial(tipo, dia, horas, precio)
            flash("Precio especial guardado.", "ok")
            return redirect(url_for("tipos.listar"))
        flash(error)
    return render_template("tipos/especial.html", tipos=tipos, tipo=tipo, dias=dias, dia=dia,
                           nombres=DIAS, time=time, turnos=turnos, marcadas=request.form.getlist("horas", type=int))


@bp.route("/especiales/<int:id>/editar", methods=["GET", "POST"])
@login_required
def editar_especial(id):
    especial = propio_o_404(PrecioEspecial, id)
    tipo, dia = especial.tipo, especial.dia_semana
    turnos = turnos_para_elegir(tipo, dia, especial)
    marcadas = especial.horas
    if request.method == "POST":
        marcadas, precio, error = leer_especial(request.form, tipo, turnos)
        if not error:
            guardar_especial(tipo, dia, marcadas, precio, especial)
            flash("Precio especial actualizado.", "ok")
            return redirect(url_for("tipos.listar"))
        flash(error)
    return render_template("tipos/especial.html", especial=especial, tipo=tipo, dia=dia,
                           nombres=DIAS, time=time, turnos=turnos, marcadas=marcadas)


@bp.route("/especiales/<int:id>/quitar", methods=["POST"])
@login_required
def quitar_especial(id):
    db.session.delete(propio_o_404(PrecioEspecial, id))
    db.session.commit()
    flash("Listo, ese horario vuelve al precio normal.", "ok")
    return redirect(url_for("tipos.listar"))
