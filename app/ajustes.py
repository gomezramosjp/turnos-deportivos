"""Ajustes del complejo, en tres ventanas: Tu complejo, Reservas y Cobros."""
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
    "veces_mover": (0, 3, "Las veces que se puede mover un turno tienen que ser de 0 a 3."),
    "dias_reserva": (1, 14, "Los días para reservar tienen que ser de 1 a 14."),
}
MAX_DIRECCION = 100
MAX_AVISO = 200


def leer_complejo(form):
    """Los datos de Tu complejo validados, o None (y deja el mensaje de error)."""
    nombre = " ".join(form.get("nombre", "").split())
    if not 2 <= len(nombre) <= 40:
        flash("El nombre tiene que tener de 2 a 40 letras.")
        return None
    tel_texto = form.get("whatsapp", "").strip()
    telefono = limpiar_telefono(tel_texto) if tel_texto else ""   # opcional
    if telefono is None:
        flash("WhatsApp inválido: código de área + número, sin 0 ni 15. Ej: 2644123456")
        return None
    direccion = " ".join(form.get("direccion", "").split())
    # El navegador manda cada renglón con \r\n, que contaría como dos letras
    aviso = form.get("aviso", "").replace("\r\n", "\n").strip()
    if len(direccion) > MAX_DIRECCION or len(aviso) > MAX_AVISO:
        flash(f"La dirección puede tener hasta {MAX_DIRECCION} letras y el aviso hasta {MAX_AVISO}.")
        return None
    # wa.me necesita el número con 549 adelante
    return {"nombre": nombre, "whatsapp": f"549{telefono}" if telefono else "",
            "direccion": direccion, "aviso": aviso}


def leer_reservas(form):
    """Los números de Reservas validados, o None (y deja el mensaje de error)."""
    datos = {}
    for campo, (minimo, maximo, mensaje) in RANGOS.items():
        valor = form.get(campo, type=int)
        if valor is None or not minimo <= valor <= maximo:
            flash(mensaje)
            return None
        datos[campo] = valor
    return datos


def guardar(datos):
    """Cambia solo los campos de esa ventana. Con None (datos inválidos) no hace nada."""
    if datos is None:
        return
    for campo, valor in datos.items():
        setattr(Complejo.actual(), campo, valor)
    db.session.commit()
    flash("Listo, guardamos los cambios.", "ok")


@bp.route("/", methods=["GET", "POST"])
@login_required
def editar():
    if request.method == "POST":
        guardar(leer_complejo(request.form))
        return redirect(url_for("ajustes.editar"))
    return render_template("ajustes/complejo.html", max_direccion=MAX_DIRECCION, max_aviso=MAX_AVISO)


@bp.route("/reservas", methods=["GET", "POST"])
@login_required
def reservas():
    if request.method == "POST":
        guardar(leer_reservas(request.form))
        return redirect(url_for("ajustes.reservas"))
    return render_template("ajustes/reservas.html")


@bp.route("/cobros")
@login_required
def cobros():
    return render_template("ajustes/cobros.html",
                           cuenta=db.session.get(CuentaMP, Complejo.actual().id),
                           se_puede_conectar=bool(current_app.config["MP_APP_ID"]))
