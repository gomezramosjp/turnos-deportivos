from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import generar_fijos, lunes_de
from app.models import (Administrador, Cancha, EstadoTurno, HorarioAtencion, TipoCancha,
                        Turno, TurnoFijo)
from app.tiempo import ahora_local


@pytest.fixture
def admin(cliente, complejo):
    """Cliente HTTP con la sesión del admin iniciada."""
    usuario = Administrador(usuario="admin", password_hash="x", complejo_id=complejo.id)
    db.session.add(usuario)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(usuario.id)
    return cliente


@pytest.fixture
def miercoles():
    """Un miércoles lejano: hay lugar para moverse antes y después en la misma semana."""
    return lunes_de(ahora_local().date()) + timedelta(weeks=3, days=2)


@pytest.fixture
def fijo(tipo, miercoles):
    fijo = TurnoFijo(
        tipo_id=tipo.id, dia_semana=2, hora_inicio=time(21),
        nombre_cliente="Pedro", telefono_cliente="2644123456", desde=miercoles,
    )
    db.session.add(fijo)
    db.session.commit()
    generar_fijos(fecha=miercoles)
    return fijo


def editar(admin, fijo, **cambios):
    datos = {
        "tipo_id": fijo.tipo_id, "dia_semana": fijo.dia_semana, "hora": fijo.hora_inicio.hour,
        "nombre": fijo.nombre_cliente, "telefono": fijo.telefono_cliente,
        "desde": fijo.desde.isoformat(), "hasta": "",
    }
    return admin.post(f"/admin/fijos/{fijo.id}/editar", data=datos | cambios,
                      follow_redirects=True).text


def turnos():
    return db.session.scalars(db.select(Turno).order_by(Turno.fecha)).all()


def ocupar(tipo, fecha, hora):
    """Ocupa todas las canchas del tipo en ese horario."""
    for cancha in db.session.scalars(db.select(Cancha).where(Cancha.tipo_id == tipo.id)):
        db.session.add(Turno(
            cancha_id=cancha.id, fecha=fecha, hora_inicio=hora, nombre_cliente="Otro",
            telefono_cliente="2644000123", codigo_reserva=f"OTRO{cancha.id}",
            precio=20000, monto_sena=5000, monto_pagado=0, estado=EstadoTurno.CONFIRMADO,
        ))
    db.session.commit()


def test_el_form_muestra_los_datos_del_fijo(admin, fijo):
    html = admin.get(f"/admin/fijos/{fijo.id}/editar").text
    assert 'value="Pedro"' in html
    assert 'value="21"' in html
    assert '<option value="2" selected>' in html


def test_cambiar_la_hora_mueve_el_turno(admin, fijo, miercoles):
    codigo = turnos()[0].codigo_reserva
    editar(admin, fijo, hora=22)
    [turno] = turnos()
    assert (turno.fecha, turno.hora_inicio) == (miercoles, time(22))
    assert turno.codigo_reserva == codigo


def test_cambiar_el_dia_no_duplica_la_semana(admin, fijo, miercoles):
    editar(admin, fijo, dia_semana=4)
    viernes = miercoles + timedelta(days=2)
    generar_fijos(fecha=viernes)
    generar_fijos(fecha=miercoles)
    assert [t.fecha for t in turnos()] == [viernes]
    generar_fijos(fecha=viernes + timedelta(weeks=1))
    assert len(turnos()) == 2


def test_lo_pagado_se_mantiene(admin, fijo):
    turnos()[0].registrar_pago(5000)
    db.session.commit()
    editar(admin, fijo, hora=22)
    [turno] = turnos()
    assert turno.hora_inicio == time(22)
    assert turno.monto_pagado == 5000
    assert turno.estado == EstadoTurno.SENADO


def test_si_no_hay_lugar_el_turno_queda_donde_estaba(admin, fijo, tipo, miercoles):
    ocupar(tipo, miercoles, time(22))
    html = editar(admin, fijo, hora=22)
    assert "no hay cancha libre a las 22:00" in html
    [turno] = [t for t in turnos() if t.turno_fijo_id == fijo.id]
    assert turno.hora_inicio == time(21)


def test_cambiar_el_nombre_no_mueve_nada(admin, fijo):
    """Si una semana se había corrido de hora, cambiar el nombre la respeta."""
    turnos()[0].hora_inicio = time(20)
    db.session.commit()
    editar(admin, fijo, nombre="Juan", telefono="2645123456")
    [turno] = turnos()
    assert (turno.nombre_cliente, turno.telefono_cliente) == ("Juan", "2645123456")
    assert turno.hora_inicio == time(20)


def test_cambiar_el_tipo_usa_su_cancha_y_su_precio(admin, fijo, complejo):
    f7 = TipoCancha(nombre="Fútbol 7", precio_hora=30000, monto_sena=8000,
                    complejo_id=complejo.id)
    db.session.add(f7)
    db.session.flush()
    db.session.add(Cancha(nombre="Grande", tipo_id=f7.id, complejo_id=complejo.id))
    db.session.commit()
    editar(admin, fijo, tipo_id=f7.id, complejo_id=complejo.id)
    [turno] = turnos()
    assert db.session.get(Cancha, turno.cancha_id).nombre == "Grande"
    assert (turno.precio, turno.monto_sena) == (30000, 8000)


def test_acortar_y_volver_a_ampliar_las_fechas(admin, fijo, miercoles):
    siguiente = miercoles + timedelta(weeks=1)
    generar_fijos(fecha=siguiente)
    editar(admin, fijo, hasta=miercoles.isoformat())
    assert [t.estado for t in turnos()] == [EstadoTurno.CONFIRMADO, EstadoTurno.CANCELADO]
    editar(admin, fijo, hasta="")
    generar_fijos(fecha=siguiente)
    activos = [t.fecha for t in turnos() if t.estado != EstadoTurno.CANCELADO]
    assert activos == [miercoles, siguiente]


def test_un_turno_pagado_fuera_de_fecha_no_se_cancela(admin, fijo, miercoles):
    turnos()[0].registrar_pago(5000)
    db.session.commit()
    html = editar(admin, fijo, desde=(miercoles + timedelta(weeks=1)).isoformat())
    assert "ya tiene un pago" in html
    assert turnos()[0].estado == EstadoTurno.SENADO


def test_una_semana_cancelada_no_vuelve_al_cambiar_el_dia(admin, fijo, miercoles):
    turnos()[0].estado = EstadoTurno.CANCELADO
    db.session.commit()
    editar(admin, fijo, dia_semana=4)
    generar_fijos(fecha=miercoles + timedelta(days=2))
    assert len(turnos()) == 1


def test_con_datos_invalidos_no_cambia_nada(admin, fijo):
    horario = db.session.scalar(db.select(HorarioAtencion).where(HorarioAtencion.dia_semana == 2))
    horario.hora_cierre = 22
    db.session.commit()
    assert "cerrado" in editar(admin, fijo, hora=22, nombre="Juan")
    db.session.refresh(fijo)
    assert (fijo.hora_inicio, fijo.nombre_cliente) == (time(21), "Pedro")


def test_un_fijo_dado_de_baja_no_se_edita(admin, fijo):
    fijo.activo = False
    db.session.commit()
    assert "ya está dado de baja" in editar(admin, fijo, hora=22)
    assert turnos()[0].hora_inicio == time(21)
