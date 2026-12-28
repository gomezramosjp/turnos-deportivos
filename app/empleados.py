"""Usuarios empleados: el dueño los crea y ellos entran solo a la agenda y los fijos."""
import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app import db
from app.models import Administrador
from app.propios import propio_o_404, propios

bp = Blueprint("empleados", __name__, url_prefix="/admin/empleados")

USUARIO_OK = re.compile(r"[a-z0-9._-]{3,30}")

# Lo único del panel que abre un empleado. Lo que se agregue después queda cerrado hasta sumarlo acá
SECCIONES_EMPLEADO = {"agenda", "fijos"}
PAGINAS_EMPLEADO = {"auth.panel"}


def frenar_empleado():
    """Corre antes de cada página: devuelve una redirección si el empleado no puede entrar."""
    if not request.path.startswith("/admin"):
        return None   # las páginas de los jugadores y el ingreso
    if not current_user.is_authenticated or not current_user.es_empleado:
        return None
    if request.blueprint in SECCIONES_EMPLEADO or request.endpoint in PAGINAS_EMPLEADO:
        return None
    flash("Esa parte la maneja el dueño del complejo.")
    return redirect(url_for("auth.panel"))


@bp.route("/")
@login_required
def listar():
    empleados = db.session.scalars(
        propios(Administrador).where(Administrador.es_empleado).order_by(Administrador.usuario)).all()
    return render_template("empleados/listado.html", empleados=empleados)


@bp.route("/nuevo", methods=["GET", "POST"])
@login_required
def nuevo():
    if request.method == "POST":
        usuario = request.form.get("usuario", "").strip().lower()
        password = request.form.get("password", "")
        if not USUARIO_OK.fullmatch(usuario):
            flash("El usuario lleva de 3 a 30 letras sin acento, números, puntos o guiones, sin espacios.")
        elif len(password) < 8:
            flash("La contraseña tiene que tener al menos 8 caracteres.")
        else:
            db.session.add(Administrador(
                usuario=usuario, password_hash=generate_password_hash(password),
                complejo_id=current_user.complejo_id, es_empleado=True))
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()   # el usuario es único en toda la plataforma
                flash(f"El usuario {usuario} ya está en uso. Probá con otro.")
            else:
                flash(f"Listo, {usuario} ya puede ingresar.", "ok")
                return redirect(url_for("empleados.listar"))
    return render_template("empleados/form.html")


@bp.route("/<int:empleado_id>/borrar", methods=["POST"])
@login_required
def borrar(empleado_id):
    empleado = propio_o_404(Administrador, empleado_id)
    if not empleado.es_empleado:
        flash("Ese usuario es dueño: no se puede borrar desde acá.")
        return redirect(url_for("empleados.listar"))
    usuario = empleado.usuario
    db.session.delete(empleado)   # si tenía la sesión abierta, se cierra sola
    db.session.commit()
    flash(f"Borraste a {usuario}. Ya no puede ingresar.", "ok")
    return redirect(url_for("empleados.listar"))
