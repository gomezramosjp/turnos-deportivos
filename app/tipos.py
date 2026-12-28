from datetime import time
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from app import db
from app.horarios import DIAS
from app.models import Complejo, PrecioEspecial, TipoCancha
from app.propios import buscar_propio, propio_o_404, propios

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


def leer_especial(form, especial=None):
    """Lee y valida un precio especial. Devuelve (datos, error)."""
    tipo = buscar_propio(TipoCancha, form.get("tipo_id", type=int))
    dia = form.get("dia_semana", type=int)
    desde = form.get("hora_desde", type=int)
    hasta = form.get("hora_hasta", type=int)
    precio = form.get("precio", type=int)
    if tipo is None or dia not in range(7) or None in (desde, hasta, precio):
        return None, "Completá tipo de cancha, día, horario y precio."
    if not 0 <= desde < hasta <= 24:
        return None, "La hora de fin tiene que ser después de la de inicio."
    if precio <= 0 or precio < tipo.monto_sena:
        return None, f"El precio especial no puede ser menor que la seña (${tipo.monto_sena:.0f})."
    normal = min(tipo.precio_normal(time(h)) for h in range(desde, hasta))
    if precio >= normal:
        return None, f"El precio especial tiene que ser menor que el normal (${normal:.0f})."
    # Dos franjas se pisan si cada una empieza antes de que termine la otra
    for otro in tipo.especiales:
        if (otro is not especial and otro.dia_semana == dia
                and desde < otro.hora_hasta and otro.hora_desde < hasta):
            return None, (f"Ya hay un precio especial el {DIAS[dia].lower()} "
                          f"de {otro.hora_desde} a {otro.hora_hasta} h para {tipo.nombre}.")
    return {"tipo_id": tipo.id, "dia_semana": dia, "hora_desde": desde,
            "hora_hasta": hasta, "precio": precio}, None


def form_especial(especial=None):
    tipos = db.session.scalars(propios(TipoCancha).order_by(TipoCancha.nombre)).all()
    return render_template("tipos/especial.html", tipos=tipos, dias=DIAS, especial=especial)


@bp.route("/especiales/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_especial():
    if request.method == "POST":
        datos, error = leer_especial(request.form)
        if error:
            flash(error)
        else:
            db.session.add(PrecioEspecial(**datos))
            db.session.commit()
            flash("Precio especial guardado.", "ok")
            return redirect(url_for("tipos.listar"))
    return form_especial()


@bp.route("/especiales/<int:id>/editar", methods=["GET", "POST"])
@login_required
def editar_especial(id):
    especial = propio_o_404(PrecioEspecial, id)
    if request.method == "POST":
        datos, error = leer_especial(request.form, especial)
        if error:
            flash(error)
        else:
            for campo, valor in datos.items():
                setattr(especial, campo, valor)
            db.session.commit()
            flash("Precio especial actualizado.", "ok")
            return redirect(url_for("tipos.listar"))
    return form_especial(especial)


@bp.route("/especiales/<int:id>/quitar", methods=["POST"])
@login_required
def quitar_especial(id):
    db.session.delete(propio_o_404(PrecioEspecial, id))
    db.session.commit()
    flash("Listo, ese horario vuelve al precio normal.", "ok")
    return redirect(url_for("tipos.listar"))
