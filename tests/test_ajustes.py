from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import cancelar_vencidos
from app.models import Administrador, Cancha, Complejo, EstadoTurno, Turno
from app.tiempo import ahora_local


@pytest.fixture
def admin(cliente, complejo):
    """Admin con la sesión iniciada."""
    admin = Administrador(usuario="admin", password_hash="x", complejo_id=complejo.id)
    db.session.add(admin)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)


def guardar(cliente, plazo=15, horas=6, dias=7, veces=1):
    cliente.post("/admin/ajustes/reservas", data={
        "plazo_sena": plazo, "horas_mover": horas, "dias_reserva": dias, "veces_mover": veces})


def guardar_complejo(cliente, nombre="Complejo Demo", whatsapp="", direccion="", aviso=""):
    cliente.post("/admin/ajustes/", data={
        "nombre": nombre, "whatsapp": whatsapp, "direccion": direccion, "aviso": aviso})


def crear_senado(manana):
    turno = Turno(
        cancha_id=db.session.scalar(db.select(Cancha.id)), fecha=manana, hora_inicio=time(20),
        nombre_cliente="Juan", telefono_cliente="2644123456", codigo_reserva="ABCD2345",
        precio=20000, monto_sena=5000, monto_pagado=5000, estado=EstadoTurno.SENADO)
    db.session.add(turno)
    db.session.commit()
    return turno


def test_el_admin_cambia_los_tiempos(cliente, admin):
    guardar(cliente, 60, 3)
    guardar(cliente, 90, 2)   # la segunda vez actualiza la misma fila
    ajustes = db.session.scalars(db.select(Complejo)).one()
    assert (ajustes.plazo_sena, ajustes.horas_mover) == (90, 2)


@pytest.mark.parametrize("malo", [
    {"plazo": 4}, {"plazo": 1441}, {"plazo": ""}, {"horas": -1}, {"horas": 73},
    {"dias": 0}, {"dias": 15}, {"veces": -1}, {"veces": 4}, {"veces": ""},
])
def test_tiempos_invalidos_no_se_guardan(cliente, admin, complejo, malo):
    guardar(cliente, **{"plazo": 60, "horas": 1, **malo})
    assert (complejo.plazo_sena, complejo.horas_mover) == (15, 6)


@pytest.mark.parametrize("malo", [
    {"nombre": " "}, {"nombre": "x" * 41}, {"whatsapp": "123"},
    {"direccion": "x" * 101}, {"aviso": "x" * 201},
])
def test_datos_invalidos_no_se_guardan(cliente, admin, complejo, malo):
    guardar_complejo(cliente, **{"nombre": "Otro", "aviso": "Hola", **malo})
    assert (complejo.nombre, complejo.aviso) == ("Complejo Demo", "")


def test_cada_ventana_guarda_solo_lo_suyo(cliente, admin, complejo):
    guardar_complejo(cliente, nombre="La Redonda", direccion="Mitre 1234", aviso="Hola")
    guardar(cliente, 60, 3, veces=2)
    guardar_complejo(cliente, nombre="La Redonda", aviso="Chau")
    assert (complejo.nombre, complejo.direccion, complejo.aviso) == ("La Redonda", "", "Chau")
    assert (complejo.plazo_sena, complejo.horas_mover, complejo.veces_mover) == (60, 3, 2)


def test_sin_login_no_se_cambia_nada(cliente, complejo):
    guardar(cliente, 60, 3)
    guardar_complejo(cliente, nombre="Otro")
    assert (complejo.nombre, complejo.plazo_sena, complejo.horas_mover) == ("Complejo Demo", 15, 6)


def test_el_plazo_nuevo_no_afecta_a_las_reservas_ya_hechas(cliente, admin, tipo, manana):
    def reservar(hora):
        cliente.post(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora={hora}",
                     data={"nombre": "Juan", "telefono": "2644123456"})

    reservar("20:00")                # con el plazo inicial de 15 minutos
    guardar(cliente, 60, 6)
    reservar("21:00")                # con 60 minutos
    cancelar_vencidos(ahora_local() + timedelta(minutes=30))
    estados = db.session.scalars(db.select(Turno.estado).order_by(Turno.hora_inicio)).all()
    assert estados == [EstadoTurno.CANCELADO, EstadoTurno.PENDIENTE_SENA]


@pytest.mark.parametrize("limite, se_mueve", [(5, True), (6, False)])
def test_el_limite_para_mover_es_el_configurado(cliente, admin, tipo, manana, monkeypatch,
                                                limite, se_mueve):
    guardar(cliente, 15, limite)
    turno = crear_senado(manana)
    a_las_15 = ahora_local().replace(hour=15, minute=0, second=0, microsecond=0) + timedelta(days=1)
    monkeypatch.setattr("app.tiempo.ahora_local", lambda: a_las_15)   # faltan 5 horas justas
    cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": "22:00"})
    assert (turno.hora_inicio == time(22)) == se_mueve


def test_el_nombre_y_el_whatsapp_se_ven_en_la_app(cliente, admin, tipo, manana):
    guardar_complejo(cliente, nombre="La Redonda", whatsapp="2644123456")
    assert "La Redonda" in cliente.get("/complejo-demo/").text
    assert 'value="2644123456"' in cliente.get("/admin/ajustes/").text   # sin el 549
    ticket = cliente.post(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
                          data={"nombre": "Juan", "telefono": "2644999888"},
                          follow_redirects=True).text
    assert "https://wa.me/5492644123456?" in ticket


def test_con_pocos_dias_van_todos_en_pildoras(cliente, admin, tipo):
    guardar(cliente, dias=3)
    pagina = cliente.get("/complejo-demo/").text
    hoy = ahora_local().date()
    assert f"fecha={hoy + timedelta(days=2)}" in pagina
    assert f"fecha={hoy + timedelta(days=3)}" not in pagina
    assert "data-otra-fecha" not in pagina


def test_con_muchos_dias_aparece_el_calendario(cliente, admin, tipo):
    guardar(cliente, dias=14)
    ultimo = ahora_local().date() + timedelta(days=13)
    assert f'max="{ultimo}"' in cliente.get("/complejo-demo/").text
    assert f"fecha={ultimo}&amp;hora=20:00" in cliente.get(f"/complejo-demo/?fecha={ultimo}").text


@pytest.mark.parametrize("veces, texto_antes, texto_despues", [
    (0, "comunicate con el complejo", "comunicate con el complejo"),
    (1, "una sola vez", "ya lo moviste una vez"),
    (2, "2 veces", "una vez más"),
    (3, "3 veces", "2 veces"),
])
def test_el_ticket_dice_cuantas_veces_se_puede_mover(cliente, admin, tipo, manana,
                                                     veces, texto_antes, texto_despues):
    guardar(cliente, veces=veces)
    turno = crear_senado(manana)
    assert texto_antes in cliente.get("/reservar/confirmado/ABCD2345").text
    cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": "21:00"})
    assert turno.veces_movido == min(veces, 1)
    assert texto_despues in cliente.get("/reservar/confirmado/ABCD2345").text


@pytest.mark.parametrize("veces", [0, 1, 2, 3])
def test_no_se_mueve_mas_de_lo_permitido(cliente, admin, tipo, manana, veces):
    guardar(cliente, veces=veces)
    turno = crear_senado(manana)
    for hora in ("15:00", "16:00", "17:00", "18:00"):
        cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": hora})
    assert turno.veces_movido == veces
    assert turno.hora_inicio == time([20, 15, 16, 17][veces])


def test_la_direccion_y_el_aviso_salen_en_el_ticket(cliente, admin, tipo, manana):
    crear_senado(manana)
    assert "del-complejo" not in cliente.get("/reservar/confirmado/ABCD2345").text
    guardar_complejo(cliente, direccion="Mitre 1234, San Juan", aviso="Traé <b>botines</b>\r\nSi llueve, te avisamos")
    pagina = cliente.get("/reservar/confirmado/ABCD2345").text
    assert "query=Mitre%201234%2C%20San%20Juan" in pagina
    assert "Traé &lt;b&gt;botines&lt;/b&gt;\nSi llueve" in pagina   # el HTML del dueño no se ejecuta


def test_cobros_avisa_si_no_se_puede_conectar(cliente, admin, app, monkeypatch):
    assert "Conectar Mercado Pago" in cliente.get("/admin/ajustes/cobros").text
    monkeypatch.setitem(app.config, "MP_APP_ID", "")
    pagina = cliente.get("/admin/ajustes/cobros").text
    assert "Conectar Mercado Pago" not in pagina and "Todavía no se pueden conectar" in pagina
