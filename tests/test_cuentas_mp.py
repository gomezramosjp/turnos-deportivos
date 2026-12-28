"""Conectar la cuenta de Mercado Pago de cada dueño, sin conexión real."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from app import db
from app.comandos import conectar_mp
from app.cuentas_mp import guardar_cuenta, token_de
from app.models import Administrador, Complejo, CuentaMP

MEDIO_ANIO = 15552000   # segundos que dura el permiso


@pytest.fixture
def mp(monkeypatch):
    """Mercado Pago falso: guarda los pedidos de permiso y responde con tokens numerados."""
    falso = SimpleNamespace(pedidos=[], estado=200)

    def post(url, json, timeout):
        falso.pedidos.append(json)
        n = len(falso.pedidos)
        return SimpleNamespace(status_code=falso.estado, json=lambda: {
            "access_token": f"acceso-{n}", "refresh_token": f"renovar-{n}", "expires_in": MEDIO_ANIO})

    def sdk(token):
        datos = {} if token == "malo" else {"email": "ana@mp.com"}
        return SimpleNamespace(user=lambda: SimpleNamespace(get=lambda: {"response": datos}))

    monkeypatch.setattr("app.cuentas_mp.requests.post", post)
    monkeypatch.setattr("app.cuentas_mp.mercadopago.SDK", sdk)
    return falso


@pytest.fixture
def ana(cliente, complejo):
    """El segundo complejo, con su dueña y la sesión iniciada."""
    otro = Complejo(nombre="Ana FC", slug="ana")
    db.session.add(otro)
    db.session.flush()
    admin = Administrador(usuario="ana", password_hash="x", complejo_id=otro.id)
    db.session.add(admin)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)
    return otro


def ir_a_mp(cliente):
    """Toca Conectar y devuelve los datos con los que la app manda al dueño a MP."""
    destino = urlparse(cliente.post("/admin/mercadopago/conectar").location)
    assert destino.netloc == "auth.mercadopago.com"
    return {clave: valor[0] for clave, valor in parse_qs(destino.query).items()}


def test_conectar_guarda_la_cuenta_cifrada_en_su_complejo(cliente, mp, ana, complejo):
    pedido = ir_a_mp(cliente)
    assert pedido["redirect_uri"] == "http://localhost/admin/mercadopago/volver"
    cliente.get(f"/admin/mercadopago/volver?code=C1&state={pedido['state']}")
    assert mp.pedidos[0]["code"] == "C1" and mp.pedidos[0]["redirect_uri"] == pedido["redirect_uri"]
    cuenta = db.session.scalars(db.select(CuentaMP)).one()
    assert (cuenta.complejo_id, cuenta.nombre) == (ana.id, "ana@mp.com")
    assert "acceso" not in cuenta.access_token and "renovar" not in cuenta.refresh_token
    assert token_de(ana.id) == "acceso-1" and token_de(complejo.id) is None
    pagina = cliente.get("/admin/ajustes/cobros").text
    assert "ana@mp.com" in pagina and "acceso-1" not in pagina


@pytest.mark.parametrize("vuelta", ["code=C1", "code=C1&state=otro", "code=C1&state=ñ", "state={state}",
                                    "error=access_denied&state={state}"])
def test_una_vuelta_invalida_no_conecta_nada(cliente, mp, ana, vuelta):
    state = ir_a_mp(cliente)["state"]
    cliente.get("/admin/mercadopago/volver?" + vuelta.format(state=state))
    assert db.session.scalar(db.select(CuentaMP)) is None and mp.pedidos == []


def test_el_state_sirve_una_sola_vez(cliente, mp, ana):
    vuelta = f"/admin/mercadopago/volver?code=C1&state={ir_a_mp(cliente)['state']}"
    cliente.get(vuelta)
    cliente.get(vuelta)
    assert len(mp.pedidos) == 1


def test_si_mp_rechaza_el_codigo_se_avisa(cliente, mp, ana):
    mp.estado = 400
    vuelta = f"/admin/mercadopago/volver?code=C1&state={ir_a_mp(cliente)['state']}"
    assert "No se conectó" in cliente.get(vuelta, follow_redirects=True).text
    assert db.session.scalar(db.select(CuentaMP)) is None


@pytest.mark.parametrize("dias, estado, token", [
    (60, 200, "viejo"),       # falta mucho: no renueva
    (10, 200, "acceso-1"),    # falta poco: renueva
    (10, 400, "viejo"),       # no pudo, pero el actual todavía sirve
    (-1, 200, "acceso-1"),
    (-1, 400, None),          # vencido y sin renovar: no se cobra
])
def test_el_permiso_se_renueva_solo(mp, complejo, dias, estado, token):
    mp.estado = estado
    guardar_cuenta(complejo.id, "viejo", "renovar-0", dias * 86400).nombre = "demo@mp.com"
    db.session.commit()
    assert token_de(complejo.id) == token
    assert token_de(complejo.id) == token
    if token == "acceso-1":
        assert [p["refresh_token"] for p in mp.pedidos] == ["renovar-0"]   # cada uno se usa una vez
        cuenta = db.session.get(CuentaMP, complejo.id)
        assert cuenta.nombre == "demo@mp.com"
        assert cuenta.vence > datetime.now(timezone.utc) + timedelta(days=179)


def test_desconectar_borra_solo_la_propia(cliente, mp, ana, complejo):
    guardar_cuenta(ana.id, "a")
    guardar_cuenta(complejo.id, "b")
    db.session.commit()
    cliente.post("/admin/mercadopago/desconectar")
    assert token_de(ana.id) is None and token_de(complejo.id) == "b"


def test_si_cambia_la_clave_de_la_app_hay_que_volver_a_conectar(app, mp, complejo, monkeypatch):
    guardar_cuenta(complejo.id, "a")
    db.session.commit()
    monkeypatch.setitem(app.config, "SECRET_KEY", "otra")
    assert token_de(complejo.id) is None


def test_sin_sesion_no_se_conecta(cliente, mp):
    for respuesta in (cliente.post("/admin/mercadopago/conectar"), cliente.get("/admin/mercadopago/volver")):
        assert "/login" in respuesta.location


def test_conectar_a_mano(app, mp, complejo):
    consola = app.test_cli_runner()
    assert "ana@mp.com" in consola.invoke(conectar_mp, ["complejo-demo"], input="APP_USR-1\n").output
    assert token_de(complejo.id) == "APP_USR-1"
    assert consola.invoke(conectar_mp, ["complejo-demo", "--token", "malo"]).exit_code == 1


def test_el_aviso_es_verde_solo_si_salio_bien(cliente, mp, ana):
    state = ir_a_mp(cliente)["state"]
    vuelta = f"/admin/mercadopago/volver?code=C1&state={state}"
    assert '<p class="aviso ok">¡Listo!' in cliente.get(vuelta, follow_redirects=True).text
    assert '<p class="aviso">La conexión venció' in cliente.get(vuelta, follow_redirects=True).text
