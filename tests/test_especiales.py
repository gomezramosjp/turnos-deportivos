"""Precios rebajados por día y franja horaria."""
from datetime import time, timedelta

import pytest

from app import db
from app.disponibilidad import generar_fijos
from app.models import (Administrador, Cancha, EstadoTurno, HorarioAtencion,
                        PrecioEspecial, Turno, TurnoFijo)
from app.mover import mover_turno


@pytest.fixture
def especial(tipo, manana):
    """Mañana de 15 a 17 el turno sale $12.000 en vez de $20.000."""
    especial = PrecioEspecial(tipo_id=tipo.id, dia_semana=manana.weekday(),
                              hora_desde=15, hora_hasta=17, precio=12000)
    db.session.add(especial)
    db.session.commit()
    return especial


@pytest.fixture
def admin(cliente, complejo):
    """El cliente HTTP, con la sesión del dueño iniciada."""
    admin = Administrador(usuario="admin", password_hash="x", complejo_id=complejo.id)
    db.session.add(admin)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)
    return cliente


def cargar(admin, tipo, **cambios):
    datos = {"tipo_id": tipo.id, "dia": 0, "horas": [15], "precio": 12000, **cambios}
    admin.post("/admin/tipos/especiales/nuevo", data=datos)
    return len(db.session.scalars(db.select(PrecioEspecial)).all())


def un_turno():
    return db.session.scalars(db.select(Turno)).one()


@pytest.mark.parametrize("dias, hora, precio", [
    (0, 14, 20000), (0, 15, 12000), (0, 16, 12000), (0, 17, 20000),   # la hora de fin no entra
    (1, 15, 20000), (7, 15, 12000),                                    # solo ese día, todas las semanas
])
def test_vale_solo_ese_dia_y_en_la_franja(especial, tipo, manana, dias, hora, precio):
    assert tipo.precio_para(manana + timedelta(days=dias), time(hora)) == precio


def test_nunca_encarece_el_turno(especial, tipo, manana):
    tipo.precio_hora = 10000   # el dueño bajó el precio normal
    assert tipo.precio_para(manana, time(15)) == 10000


def test_el_jugador_ve_y_paga_el_rebajado(cliente, especial, tipo, manana):
    url = f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=15:00"
    for pagina in (f"/complejo-demo/?tipo_id={tipo.id}&fecha={manana}", url):
        html = cliente.get(pagina).text
        assert "$12.000" in html and "<s>$20.000</s>" in html
    cliente.post(url, data={"nombre": "Juan", "telefono": "2644123456"})
    assert (un_turno().precio, un_turno().monto_sena) == (12000, 5000)


def test_el_turno_reservado_mantiene_su_precio(admin, especial, tipo, manana):
    admin.post(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=15:00",
               data={"nombre": "Juan", "telefono": "2644123456"})
    admin.post(f"/admin/tipos/especiales/{especial.id}/quitar")
    assert db.session.scalar(db.select(PrecioEspecial)) is None
    assert un_turno().precio == 12000


def test_carga_manual_del_admin(admin, especial, manana):
    cancha_id = db.session.scalar(db.select(Cancha.id).where(Cancha.nombre == "Cancha 1"))
    admin.post("/admin/agenda/nuevo", data={"cancha_id": cancha_id, "fecha": manana,
                                            "hora": "15:00", "nombre": "Juan"})
    assert un_turno().precio == 12000


def test_turno_fijo(especial, tipo, manana):
    db.session.add(TurnoFijo(
        tipo_id=tipo.id, dia_semana=manana.weekday(), hora_inicio=time(16),
        nombre_cliente="Pedro", telefono_cliente="2644123456", desde=manana))
    db.session.commit()
    generar_fijos(fecha=manana)
    assert un_turno().precio == 12000


def test_mover_al_horario_rebajado(especial, tipo, manana):
    turno = Turno(
        cancha_id=db.session.scalar(db.select(Cancha.id).where(Cancha.nombre == "Cancha 1")),
        fecha=manana, hora_inicio=time(20), codigo_reserva="ABCD2345", nombre_cliente="Juan",
        telefono_cliente="2644123456", precio=20000, monto_sena=5000, monto_pagado=5000,
        estado=EstadoTurno.SENADO)
    db.session.add(turno)
    db.session.commit()
    assert mover_turno(turno, manana, time(15))
    assert (turno.precio, turno.resta) == (12000, 7000)


def test_el_dueno_lo_carga_y_lo_edita(admin, tipo):
    assert cargar(admin, tipo, horas=[15, 16]) == 1
    especial = db.session.scalar(db.select(PrecioEspecial))
    assert "15:00, 16:00" in admin.get("/admin/tipos/").text
    editar = f"/admin/tipos/especiales/{especial.id}/editar"
    assert admin.get(editar).text.count("checked") == 2
    admin.post(editar, data={"horas": [16, 17, 18], "precio": 11000})
    especial = db.session.scalars(db.select(PrecioEspecial)).one()
    assert (especial.horas, especial.precio) == ([16, 17, 18], 11000)


def test_turnos_salteados(admin, tipo):
    assert cargar(admin, tipo, horas=[18, 15, 16]) == 2
    horas = [e.horas for e in tipo.especiales]
    assert horas == [[15, 16], [18]]


@pytest.mark.parametrize("cambios", [
    {"precio": 4000},                          # menos que la seña
    {"precio": 20000},                         # no es una rebaja
    {"precio": ""},
    {"horas": []},
    {"horas": [7]},                            # el complejo abre a las 8
    {"horas": [15, 24]},
])
def test_no_guarda_datos_invalidos(admin, tipo, cambios):
    assert cargar(admin, tipo, **cambios) == 0


def test_un_turno_no_tiene_dos_precios_especiales(admin, tipo):
    cargar(admin, tipo, horas=[15, 16])
    assert "Ya en $12.000" in admin.get(f"/admin/tipos/especiales/nuevo?tipo_id={tipo.id}&dia=0").text
    assert cargar(admin, tipo, horas=[16, 17]) == 1
    assert cargar(admin, tipo, horas=[17]) == 2
    assert cargar(admin, tipo, dia=1) == 3


def test_solo_ofrece_los_dias_que_abre(admin, tipo):
    db.session.execute(db.delete(HorarioAtencion).where(HorarioAtencion.dia_semana == 6))
    db.session.commit()
    html = admin.get("/admin/tipos/especiales/nuevo").text
    assert "Sábado" in html and "Domingo" not in html


def test_la_sena_no_supera_un_precio_especial(admin, especial, tipo):
    admin.post(f"/admin/tipos/{tipo.id}/editar", data={
        "nombre": "Fútbol 5", "precio_hora": 20000, "monto_sena": 15000})
    assert tipo.monto_sena == 5000


def test_lo_de_otro_complejo_da_404(admin, especial, tipo):
    from app.models import Complejo
    otro = Complejo(nombre="Otro", slug="otro")
    db.session.add(otro)
    db.session.flush()
    tipo.complejo_id = otro.id
    db.session.commit()
    assert admin.get(f"/admin/tipos/especiales/{especial.id}/editar").status_code == 404
    assert admin.post(f"/admin/tipos/especiales/{especial.id}/quitar").status_code == 404
