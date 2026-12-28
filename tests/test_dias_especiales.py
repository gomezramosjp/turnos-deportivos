"""Feriados y asuetos: fechas cerradas o con otro horario."""
from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import generar_fijos, libres_por_tipo
from app.metricas import horas_abiertas
from app.models import Cancha, DiaEspecial, EstadoTurno, HorarioAtencion, Turno, TurnoFijo
from app.mover import mover_turno

URL = "/admin/horarios/especiales"


def especial(complejo, fecha, abre=None, cierra=None):
    dia = DiaEspecial(complejo_id=complejo.id, fecha=fecha, hora_apertura=abre, hora_cierre=cierra)
    db.session.add(dia)
    db.session.commit()
    return dia


def cargados():
    return db.session.scalars(db.select(DiaEspecial)).all()


@pytest.fixture
def turno(tipo, manana):
    """Un turno señado, mañana a las 20."""
    turno = Turno(
        cancha_id=db.session.scalar(db.select(Cancha.id).where(Cancha.nombre == "Cancha 1")),
        fecha=manana, hora_inicio=time(20), codigo_reserva="ABCD2345", nombre_cliente="Juan",
        telefono_cliente="2644123456", precio=20000, monto_sena=5000, monto_pagado=5000,
        estado=EstadoTurno.SENADO)
    db.session.add(turno)
    db.session.commit()
    return turno


def test_cerrado_no_se_puede_reservar(cliente, complejo, tipo, manana):
    especial(complejo, manana)
    assert "está cerrado" in cliente.get(f"/complejo-demo/?fecha={manana}").text
    cliente.post(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
                 data={"nombre": "Juan", "telefono": "2644123456"})
    assert db.session.scalar(db.select(Turno)) is None


def test_otro_horario_vale_solo_ese_dia(complejo, tipo, manana):
    especial(complejo, manana, 6, 10)          # abre antes que siempre (8 a 24)
    assert [h.hour for h in libres_por_tipo(tipo.id, manana)] == [6, 7, 8, 9]
    assert len(libres_por_tipo(tipo.id, manana + timedelta(days=1))) == 16


def test_abre_un_dia_que_siempre_cierra(cliente, complejo, tipo, manana):
    db.session.execute(db.delete(HorarioAtencion).filter_by(dia_semana=manana.weekday()))
    especial(complejo, manana, 10, 12)
    assert "10:00" in cliente.get(f"/complejo-demo/?fecha={manana}").text


def test_la_agenda_muestra_el_horario_de_ese_dia(admin, complejo, tipo, manana):
    especial(complejo, manana, 6, 10)
    html = admin.get(f"/admin/agenda/?fecha={manana}").text
    assert "06:00" in html and "20:00" not in html


def test_no_se_mueve_un_turno_a_un_dia_cerrado(complejo, turno, manana):
    pasado = manana + timedelta(days=1)
    especial(complejo, pasado)
    assert not mover_turno(turno, pasado, time(20))


@pytest.mark.parametrize("abre, cierra, turnos", [(None, None, 0), (8, 12, 0), (8, 22, 1)])
def test_los_fijos_no_se_generan_si_quedan_afuera(complejo, tipo, manana, abre, cierra, turnos):
    especial(complejo, manana, abre, cierra)
    db.session.add(TurnoFijo(
        tipo_id=tipo.id, dia_semana=manana.weekday(), hora_inicio=time(21),
        nombre_cliente="Pedro", telefono_cliente="2644123456", desde=manana))
    db.session.commit()
    generar_fijos(fecha=manana)
    assert len(db.session.scalars(db.select(Turno)).all()) == turnos


def test_un_fijo_nuevo_no_avisa_por_el_dia_cerrado(admin, complejo, tipo, manana):
    especial(complejo, manana)
    html = admin.post("/admin/fijos/nuevo", follow_redirects=True, data={
        "tipo_id": tipo.id, "dia_semana": manana.weekday(), "hora": 21, "nombre": "Pedro",
        "telefono": "", "desde": manana.isoformat()}).text
    assert "guardado" in html and "no quedaba ninguna cancha" not in html


def test_el_dueno_lo_carga_lo_cambia_y_lo_quita(admin, tipo, manana):
    admin.post(URL, data={"fecha": manana, "abre": "no"})
    assert "Cerrado" in admin.get("/admin/horarios/").text
    admin.post(URL, data={"fecha": manana, "abre": "si", "hora_apertura": 10, "hora_cierre": 18})
    assert [(d.hora_apertura, d.hora_cierre) for d in cargados()] == [(10, 18)]
    assert admin.get(f"{URL}?fecha={manana}").text.count("selected") == 2
    assert admin.get(f"{URL}?fecha=cualquiera").status_code == 200
    admin.post(f"{URL}/{cargados()[0].id}/quitar")
    assert cargados() == []


@pytest.mark.parametrize("datos", [
    {"fecha": ""}, {"fecha": "2020-01-01"},
    {"abre": "si"},
    {"abre": "si", "hora_apertura": 18, "hora_cierre": 10},
    {"abre": "si", "hora_apertura": 18, "hora_cierre": 25},
])
def test_no_guarda_datos_invalidos(admin, tipo, manana, datos):
    assert admin.post(URL, data={"fecha": manana, **datos}).status_code == 200
    assert cargados() == []


@pytest.mark.parametrize("datos, guarda", [
    ({"abre": "no"}, False),
    ({"abre": "si", "hora_apertura": 8, "hora_cierre": 20}, False),   # el de las 20 no entra
    ({"abre": "si", "hora_apertura": 8, "hora_cierre": 21}, True),
])
def test_con_turnos_reservados_afuera_no_se_guarda(admin, turno, manana, datos, guarda):
    admin.post(URL, data={"fecha": manana, **datos})
    assert bool(cargados()) == guarda


def test_no_se_quita_si_deja_turnos_afuera(admin, complejo, turno, manana):
    db.session.execute(db.delete(HorarioAtencion).filter_by(dia_semana=manana.weekday()))
    dia = especial(complejo, manana, 18, 22)
    admin.post(f"{URL}/{dia.id}/quitar")
    assert len(cargados()) == 1


def test_no_toca_lo_de_otro_complejo(admin, tipo, manana):
    from app.models import Complejo
    otro = Complejo(nombre="Otro", slug="otro")
    db.session.add(otro)
    db.session.flush()
    dia = especial(otro, manana)
    assert libres_por_tipo(tipo.id, manana)
    assert admin.post(f"{URL}/{dia.id}/quitar").status_code == 404


def test_metricas_descuenta_los_dias_cerrados(admin, complejo, tipo, manana):
    fin = manana + timedelta(days=1)
    assert sum(horas_abiertas(manana, fin).values()) == 16
    dia = especial(complejo, manana)
    assert sum(horas_abiertas(manana, fin).values()) == 0
    dia.hora_apertura, dia.hora_cierre = 10, 12
    assert sum(horas_abiertas(manana, fin).values()) == 2
    assert admin.get("/admin/metricas/").status_code == 200


def test_un_fijo_no_se_pasa_a_un_dia_cerrado(admin, complejo, tipo, manana):
    from app.disponibilidad import lunes_de
    lunes = lunes_de(manana) + timedelta(days=7)        # la semana que viene, sin turnos empezados
    fijo = TurnoFijo(tipo_id=tipo.id, dia_semana=0, hora_inicio=time(20), nombre_cliente="Pedro",
                     telefono_cliente="", desde=lunes)
    db.session.add(fijo)
    db.session.commit()
    generar_fijos(fecha=lunes)
    especial(complejo, lunes + timedelta(days=1))
    html = admin.post(f"/admin/fijos/{fijo.id}/editar", follow_redirects=True, data={
        "tipo_id": tipo.id, "dia_semana": 1, "hora": 20, "nombre": "Pedro", "telefono": "",
        "desde": lunes.isoformat()}).text
    assert "está cerrado a las 20:00" in html
    turno = db.session.scalars(db.select(Turno).where(Turno.fecha <= lunes)).one()
    assert turno.fecha == lunes
