from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app import db
from app.models import Configuracion

bp = Blueprint("ajustes", __name__, url_prefix="/admin/ajustes")


@bp.route("/", methods=["GET", "POST"])
@login_required
def editar():
    """El dueño define los tiempos de seña y de cambio de turno."""
    ajustes = Configuracion.actual()
    if request.method == "POST":
        plazo = request.form.get("plazo_sena", type=int)
        horas = request.form.get("horas_mover", type=int)
        if plazo is None or not 5 <= plazo <= 1440:
            flash("El plazo para señar tiene que ser de 5 a 1440 minutos (24 horas).")
        elif horas is None or not 0 <= horas <= 72:
            flash("El límite para mover tiene que ser de 0 a 72 horas.")
        else:
            ajustes.plazo_sena, ajustes.horas_mover = plazo, horas
            db.session.add(ajustes)   # la primera vez crea la fila; después la actualiza
            db.session.commit()
            flash("Listo, guardamos los tiempos.")
        return redirect(url_for("ajustes.editar"))
    return render_template("ajustes.html", ajustes=ajustes)
