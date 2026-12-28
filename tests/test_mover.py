from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import generar_fijos
from app.models import Administrador, Cancha, EstadoTurno, Turno, TurnoFijo
from app.mover import mover_turno
from app.tiempo import ahora_local, inicio_turno


def crear_turno(fecha, hora=20, codigo="ABCD2345", cancha="Cancha 1", **datos):
    """Un turno señado de $20.000, salvo que se indique otra cosa."""
    valores = {"precio": 20000, "monto_sena": 5000, "monto_pagado": 5000,
               "estado": EstadoTurno.SENADO, **datos}
    turno = Turno(
        cancha_id=db.session.scalar(db.select(Cancha.id).where(Cancha.nombre == cancha)),
        fecha=fecha, hora_inicio=time(hora), codigo_reserva=codigo,
        nombre_cliente="Juan", telefono_cliente="2644123456", **valores,
    )
    db.session.add(turno)
    db.session.commit()
    return turno


@pytest.fixture
def luz(tipo):
    """Desde las 21 hs el turno sale $26.000."""
    tipo.hora_luz, tipo.precio_luz = 21, 26000
    db.session.commit()


def test_mover_mantiene_la_sena_y_libera_el_horario(tipo, manana):
    turno = crear_turno(manana)
    cancha_id = turno.cancha_id
    assert mover_turno(turno, manana, time(22))
    assert (turno.hora_inicio, turno.cancha_id) == (time(22), cancha_id)
    assert (turno.monto_pagado, turno.estado) == (5000, EstadoTurno.SENADO)
    crear_turno(manana, codigo="OTRO2345")      # las 20 quedaron libres


def test_si_su_cancha_esta_ocupada_va_a_otra(tipo, manana):
    turno = crear_turno(manana)
    ocupado = crear_turno(manana, hora=22, codigo="OTRO2345")
    assert mover_turno(turno, manana, time(22))
    assert turno.cancha_id != ocupado.cancha_id


def test_sin_canchas_libres_no_se_mueve(tipo, manana):
    turno = crear_turno(manana)
    crear_turno(manana, hora=22, codigo="OTRO2345")
    crear_turno(manana, hora=22, codigo="OTRO2346", cancha="Cancha 2")
    assert not mover_turno(turno, manana, time(22))
    assert turno.hora_inicio == time(20)


def test_pagado_que_pasa_a_horario_con_luz_queda_debiendo(luz, manana):
    turno = crear_turno(manana, monto_pagado=20000, estado=EstadoTurno.PAGADO)
    assert mover_turno(turno, manana, time(22))
    assert (turno.estado, turno.resta) == (EstadoTurno.SENADO, 6000)


def test_pagado_que_pasa_a_horario_mas_barato_sigue_pagado(luz, manana):
    turno = crear_turno(manana, hora=22, precio=26000, monto_pagado=26000,
                        estado=EstadoTurno.PAGADO)
    assert mover_turno(turno, manana, time(20))
    assert (turno.estado, turno.resta) == (EstadoTurno.PAGADO, 0)


def test_el_fijo_no_cambia_de_dia(tipo, manana):
    db.session.add(TurnoFijo(
        tipo_id=tipo.id, dia_semana=manana.weekday(), hora_inicio=time(21),
        nombre_cliente="Pedro", telefono_cliente="2644123456", desde=manana))
    db.session.commit()
    generar_fijos()
    turno = db.session.scalar(db.select(Turno))
    assert not mover_turno(turno, manana + timedelta(days=1), time(21))
    assert mover_turno(turno, manana, time(22))
    generar_fijos()
    assert len(db.session.scalars(db.select(Turno)).all()) == 1


def test_el_cliente_mueve_una_sola_vez(cliente, tipo, manana):
    turno = crear_turno(manana)
    for hora in ("22:00", "23:00"):
        cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": hora})
    assert turno.hora_inicio == time(22)


def test_mover_un_turno_no_bloquea_el_otro(cliente, tipo, manana):
    uno, dos = crear_turno(manana), crear_turno(manana, hora=21, codigo="OTRO2345")
    cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": "22:00"})
    assert "Mové tu turno" in cliente.get("/reservar/confirmado/OTRO2345").text
    cliente.post("/reservar/mover/OTRO2345", data={"fecha": manana, "hora": "23:00"})
    assert (uno.hora_inicio, dos.hora_inicio) == (time(22), time(23))


@pytest.mark.parametrize("horas, datos, motivo", [
    (24, {"movido_por_cliente": True}, "ya lo moviste una vez"),
    (24, {"monto_pagado": 0, "estado": EstadoTurno.CONFIRMADO}, "no tiene la seña paga"),
    (3, {}, "hasta 6 horas antes"),
    (-1, {}, "ya empezó"),
])
def test_el_ticket_dice_por_que_no_se_puede_mover(cliente, tipo, manana, monkeypatch,
                                                  horas, datos, motivo):
    crear_turno(manana, **datos)
    ahora = inicio_turno(manana, time(20)) - timedelta(hours=horas)
    monkeypatch.setattr("app.tiempo.ahora_local", lambda: ahora)
    pagina = cliente.get("/reservar/confirmado/ABCD2345").text
    assert motivo in pagina and "Mové tu turno" not in pagina


@pytest.mark.parametrize("estado", [EstadoTurno.PENDIENTE_SENA, EstadoTurno.CANCELADO])
def test_el_cliente_no_mueve_sin_sena_ni_cancelado(cliente, tipo, manana, estado):
    turno = crear_turno(manana, monto_pagado=0, estado=estado)
    cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": "22:00"})
    assert turno.hora_inicio == time(20)


def test_el_cliente_no_mueve_a_menos_de_6_horas(cliente, tipo, manana, monkeypatch):
    turno = crear_turno(manana)
    tarde = ahora_local().replace(hour=15, minute=0) + timedelta(days=1)   # faltan 5 horas
    monkeypatch.setattr("app.tiempo.ahora_local", lambda: tarde)
    cliente.post("/reservar/mover/ABCD2345", data={"fecha": manana, "hora": "22:00"})
    assert turno.hora_inicio == time(20)


def test_mover_desde_la_agenda_pide_login(cliente, tipo, manana):
    turno = crear_turno(manana)
    cliente.post(f"/admin/agenda/turno/{turno.id}/mover", data={"fecha": manana, "hora": "22:00"})
    assert turno.hora_inicio == time(20)


@pytest.mark.parametrize("dias, se_mueve", [(-1, False), (0, True)])
def test_el_admin_mueve_hasta_el_mismo_dia(cliente, complejo, tipo, manana, dias, se_mueve):
    admin = Administrador(usuario="admin", password_hash="x", complejo_id=complejo.id)
    db.session.add(admin)
    turno = crear_turno(ahora_local().date() + timedelta(days=dias))
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)
    cliente.post(f"/admin/agenda/turno/{turno.id}/mover", data={"fecha": manana, "hora": "22:00"})
    assert (turno.fecha == manana) == se_mueve
