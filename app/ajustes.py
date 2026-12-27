from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app import db
from app.models import Complejo, CuentaMP
from app.validaciones import limpiar_telefono

bp = Blueprint("ajustes", __name__, url_prefix="/admin/ajustes")

# campo: (mínimo, máximo, mensaje si está fuera de rango)
RANGOS = {
    "plazo_sena": (5, 1440, "El plazo para señar tiene que ser de 5 a 1440 minutos (24 horas)."),
    "horas_mover": (0, 72, "El límite para mover tiene que ser de 0 a 72 horas."),
    "dias_reserva": (1, 14, "Los días para reservar tienen que ser de 1 a 14."),
}


def leer_ajustes(form):
    """Los ajustes validados en un diccionario, o None (y deja el mensaje de error)."""
    nombre = " ".join(form.get("nombre", "").split())
    if not 2 <= len(nombre) <= 40:
        flash("El nombre tiene que tener de 2 a 40 letras.")
        return None
    tel_texto = form.get("whatsapp", "").strip()
    telefono = limpiar_telefono(tel_texto) if tel_texto else ""   # opcional
    if telefono is None:
        flash("WhatsApp inválido: código de área + número, sin 0 ni 15. Ej: 2644123456")
        return None
    # wa.me necesita el número con 549 adelante
    datos = {"nombre": nombre, "whatsapp": f"549{telefono}" if telefono else ""}
    for campo, (minimo, maximo, mensaje) in RANGOS.items():
        valor = form.get(campo, type=int)
        if valor is None or not minimo <= valor <= maximo:
            flash(mensaje)
            return None
        datos[campo] = valor
    return datos


@bp.route("/", methods=["GET", "POST"])
@login_required
def editar():
    """El dueño define los datos del complejo y los tiempos de reserva."""
    complejo = Complejo.actual()
    if request.method == "POST":
        datos = leer_ajustes(request.form)
        if datos:
            for campo, valor in datos.items():
                setattr(complejo, campo, valor)
            db.session.commit()
            flash("Listo, guardamos los ajustes.", "ok")
        return redirect(url_for("ajustes.editar"))
    return render_template("ajustes.html", cuenta=db.session.get(CuentaMP, complejo.id),
                           se_puede_conectar=bool(current_app.config["MP_APP_ID"]))
