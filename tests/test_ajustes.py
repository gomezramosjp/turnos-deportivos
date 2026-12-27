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


def guardar(cliente, plazo=15, horas=6, dias=7, nombre="Complejo Demo", whatsapp=""):
    cliente.post("/admin/ajustes/", data={
        "plazo_sena": plazo, "horas_mover": horas, "dias_reserva": dias,
        "nombre": nombre, "whatsapp": whatsapp})


def test_el_admin_cambia_los_tiempos(cliente, admin):
    guardar(cliente, 60, 3)
    guardar(cliente, 90, 2)   # la segunda vez actualiza la misma fila
    ajustes = db.session.scalars(db.select(Complejo)).one()
    assert (ajustes.plazo_sena, ajustes.horas_mover) == (90, 2)


@pytest.mark.parametrize("malo", [
    {"plazo": 4}, {"plazo": 1441}, {"plazo": ""}, {"horas": -1}, {"horas": 73},
    {"dias": 0}, {"dias": 15}, {"nombre": " "}, {"nombre": "x" * 41}, {"whatsapp": "123"},
])
def test_valores_invalidos_no_se_guardan(cliente, admin, complejo, malo):
    guardar(cliente, **{"nombre": "Otro", "plazo": 60, **malo})
    assert (complejo.nombre, complejo.plazo_sena) == ("Complejo Demo", 15)


def test_sin_login_no_se_cambia_nada(cliente, complejo):
    guardar(cliente, 60, 3)
    assert (complejo.plazo_sena, complejo.horas_mover) == (15, 6)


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
    turno = Turno(
        cancha_id=db.session.scalar(db.select(Cancha.id)), fecha=manana, hora_inicio=time(20),
        nombre_cliente="Juan", telefono_cliente="2644123456", codigo_reserva="ABCD2345",
        precio=20000, monto_sena=5000, monto_pagado=5000, estado=EstadoTurno.SENADO)
    db.session.add(turno)
    db.session.commit()
    a_las_15 = ahora_local().replace(hour=15, minute=0, second=0, microsecond=0) + timedelta(days=1)
    monkeypatch.setattr("app.tiempo.ahora_local", lambda: a_las_15)   # faltan 5 horas justas
    cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": "22:00"})
    assert (turno.hora_inicio == time(22)) == se_mueve


def test_el_nombre_y_el_whatsapp_se_ven_en_la_app(cliente, admin, tipo, manana):
    guardar(cliente, nombre="La Redonda", whatsapp="2644123456")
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
