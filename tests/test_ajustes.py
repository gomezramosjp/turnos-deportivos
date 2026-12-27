from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import cancelar_vencidos
from app.models import Administrador, Cancha, Configuracion, EstadoTurno, Turno
from app.tiempo import ahora_local


@pytest.fixture
def admin(cliente):
    """Admin con la sesión iniciada."""
    admin = Administrador(usuario="admin", password_hash="x")
    db.session.add(admin)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)


def guardar(cliente, plazo, horas):
    cliente.post("/admin/ajustes/", data={"plazo_sena": plazo, "horas_mover": horas})


def test_el_admin_cambia_los_tiempos(cliente, admin):
    guardar(cliente, 60, 3)
    guardar(cliente, 90, 2)   # la segunda vez actualiza la misma fila
    ajustes = db.session.scalars(db.select(Configuracion)).one()
    assert (ajustes.plazo_sena, ajustes.horas_mover) == (90, 2)


@pytest.mark.parametrize("plazo, horas", [(4, 6), (1441, 6), (15, -1), (15, 73), ("", 6)])
def test_valores_invalidos_no_se_guardan(cliente, admin, plazo, horas):
    guardar(cliente, plazo, horas)
    assert db.session.scalar(db.select(Configuracion)) is None


def test_sin_login_no_se_cambia_nada(cliente):
    guardar(cliente, 60, 3)
    assert db.session.scalar(db.select(Configuracion)) is None


def test_el_plazo_nuevo_no_afecta_a_las_reservas_ya_hechas(cliente, admin, tipo, manana):
    def reservar(hora):
        cliente.post(f"/reservar/nuevo?tipo_id={tipo.id}&fecha={manana}&hora={hora}",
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
