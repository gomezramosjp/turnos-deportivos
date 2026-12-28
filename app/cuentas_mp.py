"""La cuenta de Mercado Pago de cada complejo: conectarla, renovarla y usarla para cobrar."""
import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import mercadopago
import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import Blueprint, current_app, flash, redirect, request, session, url_for
from flask_login import login_required

from app import db
from app.models import Complejo, CuentaMP

bp = Blueprint("cuentas_mp", __name__, url_prefix="/admin/mercadopago")

URL_AUTORIZAR = "https://auth.mercadopago.com/authorization"
URL_TOKEN = "https://api.mercadopago.com/oauth/token"
RENOVAR_ANTES = timedelta(days=30)   # el permiso dura 180 días


# --- Los tokens se guardan cifrados: quien vea la base no puede usarlos ---

def cifrador():
    """Cifra y descifra con una clave que sale de SECRET_KEY."""
    clave = hashlib.sha256(current_app.config["SECRET_KEY"].encode()).digest()
    return Fernet(base64.urlsafe_b64encode(clave))


def cifrar(texto):
    return cifrador().encrypt(texto.encode()).decode()


def descifrar(texto):
    """El texto original, o None si SECRET_KEY cambió: en ese caso hay que volver a conectar."""
    try:
        return cifrador().decrypt(texto.encode()).decode()
    except InvalidToken:
        return None


# --- Conexión con Mercado Pago (OAuth) ---

def pedir_token(**datos):
    """Pide o renueva el permiso. Devuelve la respuesta de MP, o None si falló."""
    try:
        respuesta = requests.post(URL_TOKEN, timeout=15, json={
            "client_id": current_app.config["MP_APP_ID"],
            "client_secret": current_app.config["MP_CLIENT_SECRET"],
            **datos,
        })
    except requests.RequestException:
        current_app.logger.exception("No se pudo hablar con Mercado Pago")
        return None
    if respuesta.status_code != 200:
        # Solo el código de error: la respuesta podría traer datos de la cuenta
        current_app.logger.error("MP rechazó el permiso: %s", respuesta.status_code)
        return None
    return respuesta.json()


def guardar_cuenta(complejo_id, token, refresh_token=None, segundos=None):
    """Crea o actualiza la cuenta del complejo."""
    cuenta = db.session.get(CuentaMP, complejo_id) or CuentaMP(complejo_id=complejo_id)
    cuenta.access_token = cifrar(token)
    cuenta.refresh_token = cifrar(refresh_token) if refresh_token else None
    cuenta.vence = datetime.now(timezone.utc) + timedelta(seconds=segundos) if segundos else None
    db.session.add(cuenta)
    return cuenta


def nombre_de_cuenta(token):
    """El mail o el usuario de la cuenta, para que el dueño vea cuál conectó."""
    datos = mercadopago.SDK(token).user().get()["response"]
    return (datos.get("email") or datos.get("nickname") or "")[:100]


def token_de(complejo_id):
    """El token para cobrar en la cuenta de ese complejo, o None si no tiene una conectada."""
    cuenta = db.session.get(CuentaMP, complejo_id)
    if cuenta is None:
        return None
    ahora = datetime.now(timezone.utc)
    if cuenta.vence and cuenta.vence - ahora < RENOVAR_ANTES:
        # Cada refresh_token sirve una sola vez: el bloqueo evita que dos pedidos lo usen juntos
        db.session.refresh(cuenta, with_for_update=True)
        if cuenta.vence - ahora < RENOVAR_ANTES:
            refresh_token = descifrar(cuenta.refresh_token)
            datos = refresh_token and pedir_token(grant_type="refresh_token",
                                                  refresh_token=refresh_token)
            if datos:
                guardar_cuenta(complejo_id, datos["access_token"], datos["refresh_token"],
                               datos["expires_in"])
        db.session.commit()   # guarda y libera el bloqueo
        if cuenta.vence < ahora:
            return None       # no se pudo renovar: el dueño tiene que volver a conectar
    return descifrar(cuenta.access_token)


def sdk_de(complejo_id):
    """El SDK de Mercado Pago con la cuenta de ese complejo, o None."""
    token = token_de(complejo_id)
    return mercadopago.SDK(token) if token else None


@bp.route("/conectar", methods=["POST"])
@login_required
def conectar():
    """Lleva al dueño a Mercado Pago para que autorice a la app."""
    if not current_app.config["MP_APP_ID"]:
        flash("Todavía no se pueden conectar cuentas de Mercado Pago.")
        return redirect(url_for("ajustes.cobros"))
    # state: un número al azar que MP devuelve. Prueba que la vuelta es de este pedido
    session["mp_state"] = secrets.token_urlsafe(32)
    pedido = requests.Request("GET", URL_AUTORIZAR, params={
        "client_id": current_app.config["MP_APP_ID"],
        "response_type": "code",
        "platform_id": "mp",
        "state": session["mp_state"],
        "redirect_uri": url_for("cuentas_mp.volver", _external=True),
    })
    return redirect(pedido.prepare().url)


@bp.route("/volver")
@login_required
def volver():
    """Mercado Pago devuelve al dueño acá, con un código que se cambia por el permiso."""
    esperado = session.pop("mp_state", None)   # sirve una sola vez
    recibido = request.args.get("state", "")
    if not esperado or not secrets.compare_digest(esperado.encode(), recibido.encode()):
        flash("La conexión venció. Probá de nuevo.")
        return redirect(url_for("ajustes.cobros"))
    codigo = request.args.get("code")
    datos = codigo and pedir_token(grant_type="authorization_code", code=codigo,
                                   redirect_uri=url_for("cuentas_mp.volver", _external=True))
    if not datos:
        flash("No se conectó la cuenta de Mercado Pago. Probá de nuevo.")
        return redirect(url_for("ajustes.cobros"))
    cuenta = guardar_cuenta(Complejo.actual().id, datos["access_token"],
                            datos.get("refresh_token"), datos.get("expires_in"))
    cuenta.nombre = nombre_de_cuenta(datos["access_token"])
    db.session.commit()
    flash("¡Listo! Las señas van a tu cuenta de Mercado Pago.", "ok")
    return redirect(url_for("ajustes.cobros"))


@bp.route("/desconectar", methods=["POST"])
@login_required
def desconectar():
    cuenta = db.session.get(CuentaMP, Complejo.actual().id)
    if cuenta:
        db.session.delete(cuenta)
        db.session.commit()
    flash("Desconectaste Mercado Pago. Tus clientes ya no pueden señar online.", "ok")
    return redirect(url_for("ajustes.cobros"))
