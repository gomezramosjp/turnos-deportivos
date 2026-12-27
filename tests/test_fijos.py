from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import generar_fijos, libres_por_tipo
from app.models import Administrador, EstadoTurno, Turno, TurnoFijo


@pytest.fixture
def fijo(tipo, manana):
    """Turno fijo semanal, el día de la semana de mañana."""
    fijo = TurnoFijo(
        tipo_id=tipo.id, dia_semana=manana.weekday(), hora_inicio=time(21),
        nombre_cliente="Pedro", telefono_cliente="2644123456", desde=manana,
    )
    db.session.add(fijo)
    db.session.commit()
    return fijo


def test_el_fijo_se_genera_una_sola_vez(fijo, manana):
    generar_fijos()
    generar_fijos()
    turnos = db.session.scalars(db.select(Turno)).all()
    assert len(turnos) == 1
    assert turnos[0].fecha == manana
    assert turnos[0].estado == EstadoTurno.CONFIRMADO


def test_un_fijo_cancelado_no_vuelve_a_aparecer(fijo):
    generar_fijos()
    turno = db.session.scalar(db.select(Turno))
    turno.estado = EstadoTurno.CANCELADO    # cancelado solo esta semana
    db.session.commit()

    generar_fijos()
    turnos = db.session.scalars(db.select(Turno)).all()
    assert len(turnos) == 1
    assert turnos[0].estado == EstadoTurno.CANCELADO


def test_la_agenda_crea_los_fijos_de_un_dia_lejano(cliente, fijo, manana, complejo):
    admin = Administrador(usuario="admin", password_hash="x", complejo_id=complejo.id)
    db.session.add(admin)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)
    lejos = manana + timedelta(weeks=4)
    for _ in range(2):   # mirar dos veces no lo repite
        assert "Pedro" in cliente.get(f"/admin/agenda/?fecha={lejos}").text
    fechas = db.session.scalars(db.select(Turno.fecha).where(Turno.fecha == lejos)).all()
    assert len(fechas) == 1


def test_al_buscar_lugar_lejos_se_cuenta_el_fijo(fijo, tipo, manana):
    lejos = manana + timedelta(weeks=4)
    assert len(libres_por_tipo(tipo.id, lejos)[time(21)]) == 1   # una de las 2 canchas
