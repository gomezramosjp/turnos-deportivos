"""Cada complejo tiene su dirección, y los links de antes siguen andando."""
from datetime import time

import pytest

from app import db
from app.models import (Administrador, Cancha, Complejo, EstadoTurno, HorarioAtencion, TipoCancha, Turno)


@pytest.fixture
def pepe(tipo):
    """Un segundo complejo, con otros precios, horarios y ajustes."""
    pepe = Complejo(nombre="Pepe FC", slug="pepe", plazo_sena=60, dias_reserva=3)
    db.session.add(pepe)
    db.session.flush()
    f7 = TipoCancha(nombre="Fútbol 7", precio_hora=30000, monto_sena=9000, complejo_id=pepe.id)
    db.session.add(f7)
    db.session.flush()
    db.session.add(Cancha(nombre="Cancha 1", tipo_id=f7.id, complejo_id=pepe.id))
    for dia in range(7):
        db.session.add(HorarioAtencion(dia_semana=dia, hora_apertura=18, hora_cierre=22,
                                       complejo_id=pepe.id))
    db.session.commit()
    return pepe


def reservar(cliente, slug, tipo_id, fecha, telefono="2644123456"):
    return cliente.post(f"/{slug}/nuevo?tipo_id={tipo_id}&fecha={fecha}&hora=20:00",
                        data={"nombre": "Juan", "telefono": telefono}, follow_redirects=True)


def tipo_de(complejo):
    return db.session.scalar(db.select(TipoCancha.id).filter_by(complejo_id=complejo.id))


def test_cada_direccion_muestra_su_complejo(cliente, pepe, manana):
    demo = cliente.get(f"/complejo-demo/?fecha={manana}").text
    suyo = cliente.get(f"/pepe/?fecha={manana}").text
    assert "Complejo Demo" in demo and "$20.000" in demo and "Pepe FC" not in demo
    assert "Pepe FC" in suyo and "$30.000" in suyo and "Complejo Demo" not in suyo
    assert "10:00" in demo and "10:00" not in suyo   # Pepe abre a las 18
    assert "/pepe/nuevo?" in suyo and "/complejo-demo/" not in suyo


def test_reservar_en_el_segundo_complejo(cliente, pepe, manana):
    ticket = reservar(cliente, "pepe", tipo_de(pepe), manana).text
    turno = db.session.scalar(db.select(Turno))
    assert db.session.get(Cancha, turno.cancha_id).complejo_id == pepe.id
    assert (turno.precio, turno.plazo_sena) == (30000, 60)
    assert "Pepe FC" in ticket and "Complejo Demo" not in ticket
    # El aviso de "tu turno" sale solo en el complejo donde reservó
    assert turno.codigo_reserva in cliente.get("/pepe/").text
    assert turno.codigo_reserva not in cliente.get("/complejo-demo/").text


def test_no_se_reserva_un_tipo_de_otro_complejo(cliente, pepe, tipo, manana):
    reservar(cliente, "pepe", tipo.id, manana)
    assert db.session.scalar(db.select(Turno)) is None


def test_el_tope_de_pendientes_es_por_complejo(cliente, pepe, complejo, tipo, manana):
    for hora in ("20:00", "21:00"):
        cliente.post(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora={hora}",
                     data={"nombre": "Juan", "telefono": "2644123456"})
    assert "Turno apartado" in reservar(cliente, "pepe", tipo_de(pepe), manana).text


@pytest.mark.parametrize("horas, se_puede", [(0, True), (72, False)])
def test_el_ticket_usa_los_ajustes_de_su_complejo(cliente, pepe, manana, horas, se_puede):
    pepe.horas_mover = horas
    db.session.add(Turno(
        cancha_id=db.session.scalar(db.select(Cancha.id).filter_by(complejo_id=pepe.id)),
        fecha=manana, hora_inicio=time(20), nombre_cliente="Juan", telefono_cliente="2644123456",
        codigo_reserva="PEPE2345", precio=30000, monto_sena=9000, monto_pagado=9000,
        estado=EstadoTurno.SENADO))
    db.session.commit()
    pagina = cliente.get("/reservar/confirmado/PEPE2345").text
    assert "Pepe FC" in pagina and 'href="/pepe/"' in pagina
    assert ("Mové tu turno" in pagina) == se_puede


def test_buscar_un_codigo_de_otro_complejo_muestra_el_correcto(cliente, pepe, manana):
    reservar(cliente, "pepe", tipo_de(pepe), manana)
    codigo = db.session.scalar(db.select(Turno.codigo_reserva))
    pagina = cliente.get(f"/complejo-demo/cancelar?codigo={codigo}").text
    assert "Pepe FC" in pagina and "Complejo Demo" not in pagina
    respuesta = cliente.post(f"/pepe/cancelar?codigo={codigo}")
    assert respuesta.location == f"/pepe/cancelar?codigo={codigo}"
    assert db.session.scalar(db.select(Turno.estado)) == EstadoTurno.CANCELADO


@pytest.mark.parametrize("vieja, nueva", [
    ("/reservar/", "/complejo-demo/"),
    ("/reservar/cancelar", "/complejo-demo/cancelar"),
    ("/reservar/cancelar?codigo=ABCD2345", "/complejo-demo/cancelar?codigo=ABCD2345"),
    ("/pepe", "/pepe/"),
])
def test_los_links_viejos_siguen_andando(cliente, pepe, vieja, nueva):
    assert cliente.get(vieja).location.removeprefix("http://localhost") == nueva


@pytest.mark.parametrize("url, estado", [
    ("/no-existe/", 404), ("/no-existe/nuevo", 404), ("/reservar/confirmado/NOEXISTE", 404),
    ("/PEPE/", 200), ("/login", 200), ("/admin", 302),
])
def test_direcciones_raras(cliente, pepe, url, estado):
    assert cliente.get(url).status_code == estado


def test_la_portada_es_de_la_marca(app, cliente, pepe):
    pagina = cliente.get("/")
    assert pagina.status_code == 200
    assert app.config["MARCA"] in pagina.text
    assert 'href="/login"' in pagina.text                          # Soy dueño
    assert 'href="/complejo-demo/"' in pagina.text                 # Probar la demo
    assert "Pepe FC" not in pagina.text                            # no muestra a los clientes
    assert "https://wa.me/5492640000000" in pagina.text


def test_la_portada_sin_demo_ni_whatsapp_no_muestra_esos_botones(app, cliente, complejo, monkeypatch):
    monkeypatch.setitem(app.config, "WHATSAPP_MARCA", "")
    complejo.slug = "otro"
    db.session.commit()
    pagina = cliente.get("/")
    assert pagina.status_code == 200
    assert "wa.me" not in pagina.text and "Probar la demo" not in pagina.text


def test_antes_de_reservar_se_ve_cuanto_se_paga_en_la_cancha(cliente, pepe, manana):
    pagina = cliente.get(f"/pepe/nuevo?tipo_id={tipo_de(pepe)}&fecha={manana}&hora=20:00").text
    assert "Pagás en la cancha" in pagina


def test_la_marca_va_en_todas_las_paginas(app, cliente, pepe):
    for url in ("/pepe/", "/pepe/cancelar", "/login"):
        assert app.config["MARCA"] in cliente.get(url).text
    assert "Complejo Demo" not in cliente.get("/login").text


def test_el_dueno_ve_la_pagina_como_un_cliente(cliente, complejo, pepe):
    admin = Administrador(usuario="demo", password_hash="x", complejo_id=complejo.id)
    db.session.add(admin)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)
    pagina = cliente.get("/pepe/").text
    assert "Volver al panel" in pagina
    assert "Complejo Demo" not in pagina and "menu-admin" not in pagina
    panel = cliente.get("/admin").text
    assert "menu-admin" in panel and "Complejo Demo" in panel and "Volver al panel" not in panel
