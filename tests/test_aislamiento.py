"""Un dueño no ve ni cambia nada de otro complejo."""
from datetime import time

import pytest

from app import db
from app.comandos import crear_admin, crear_complejo
from app.disponibilidad import generar_fijos
from app.models import (Administrador, Cancha, Complejo, EstadoTurno, HorarioAtencion,
                        TipoCancha, Turno, TurnoFijo)


@pytest.fixture
def ajeno(tipo, manana):
    """Un turno y un fijo del primer complejo, con nombres fáciles de buscar en una página."""
    tipo.nombre = "TipoAjeno"
    cancha = db.session.scalar(db.select(Cancha).filter_by(nombre="Cancha 1"))
    cancha.nombre = "CanchaAjena"
    turno = Turno(
        cancha_id=cancha.id, fecha=manana, hora_inicio=time(20), nombre_cliente="ClienteAjeno",
        telefono_cliente="2644000000", codigo_reserva="AJEN2345", precio=20000, monto_sena=5000,
        monto_pagado=5000, estado=EstadoTurno.SENADO)
    fijo = TurnoFijo(tipo_id=tipo.id, dia_semana=manana.weekday(), hora_inicio=time(22),
                     nombre_cliente="FijoAjeno", telefono_cliente="2644000001", desde=manana)
    empleado = Administrador(usuario="empleado.ajeno", password_hash="x", es_empleado=True,
                             complejo_id=tipo.complejo_id)
    db.session.add_all([turno, fijo, empleado])
    db.session.commit()
    return {"id": tipo.id, "cancha": cancha, "turno_id": turno.id, "turno": turno,
            "fijo_id": fijo.id, "fijo": fijo, "tipo": tipo, "empleado_id": empleado.id}


@pytest.fixture
def pepe(cliente, ajeno):
    """Otro complejo, con su cancha y su admin con la sesión iniciada."""
    pepe = Complejo(nombre="Pepe", slug="pepe")
    db.session.add(pepe)
    db.session.flush()
    f5 = TipoCancha(nombre="Fútbol 5", precio_hora=30000, monto_sena=9000, complejo_id=pepe.id)
    admin = Administrador(usuario="pepe", password_hash="x", complejo_id=pepe.id)
    db.session.add_all([f5, admin])
    db.session.flush()
    db.session.add(Cancha(nombre="Cancha 1", tipo_id=f5.id, complejo_id=pepe.id))
    for dia in range(7):
        db.session.add(HorarioAtencion(dia_semana=dia, hora_apertura=8, hora_cierre=24,
                                       complejo_id=pepe.id))
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(admin.id)
    return pepe


def test_ninguna_ruta_del_panel_abre_un_id_ajeno(app, cliente, pepe, ajeno):
    """Recorre todas las rutas de /admin con un id: también cubre las que se agreguen después."""
    probadas = 0
    for ruta in app.url_map.iter_rules():
        if not ruta.rule.startswith("/admin") or not ruta.arguments or "dia" in ruta.arguments:
            continue   # las de horarios van por día de la semana, no por id
        ids = {nombre: ajeno[nombre] for nombre in ruta.arguments}
        if ruta.endpoint.startswith("canchas."):
            ids = {"id": ajeno["cancha"].id}
        url = ruta.rule
        for nombre, valor in ids.items():
            url = url.replace(f"<int:{nombre}>", str(valor))
        for metodo in ruta.methods & {"GET", "POST"}:
            respuesta = cliente.open(url, method=metodo, data={"estado": "CANCELADO", "monto": 1})
            assert respuesta.status_code == 404, f"{metodo} {ruta.rule}"
            probadas += 1
    assert probadas >= 10
    assert ajeno["turno"].estado == EstadoTurno.SENADO
    assert ajeno["fijo"].activo and ajeno["cancha"].activa


@pytest.mark.parametrize("url", [
    "/admin", "/admin/agenda/?fecha={fecha}", "/admin/agenda/?fecha={fecha}&tipo_id={tipo}",
    "/admin/canchas/", "/admin/canchas/nueva", "/admin/tipos/", "/admin/fijos/", "/admin/fijos/nuevo",
    "/admin/metricas/?mes={mes}", "/admin/metricas/?mes={mes}&tipo_id={tipo}", "/admin/ajustes/",
    "/admin/ajustes/reservas", "/admin/ajustes/cobros", "/admin/empleados/",
])
def test_ninguna_pagina_del_panel_muestra_algo_ajeno(cliente, pepe, ajeno, manana, url):
    url = url.format(fecha=manana, tipo=ajeno["tipo"].id, mes=f"{manana:%Y-%m}")
    respuesta = cliente.get(url, follow_redirects=True)
    assert respuesta.status_code == 200
    for dato in ("Ajen", "empleado.ajeno", "AJEN2345", "2644000000", "$5.000", "Complejo Demo"):
        assert dato not in respuesta.text


@pytest.mark.parametrize("texto", ["ajeno", "AJEN2345", "2644000000"])
def test_el_buscador_no_encuentra_turnos_ajenos(cliente, pepe, texto):
    respuesta = cliente.get(f"/admin/agenda/buscar?q={texto}")
    assert "No encontramos turnos" in respuesta.text


def test_no_se_carga_nada_en_canchas_o_tipos_ajenos(cliente, pepe, ajeno, manana):
    datos = {"nombre": "Pepe", "fecha": manana, "hora": "18:00", "cancha_id": ajeno["cancha"].id}
    cliente.post("/admin/agenda/nuevo", data=datos)
    cliente.post("/admin/canchas/nueva", data={"nombre": "Colada", "tipo_id": ajeno["tipo"].id})
    cliente.post("/admin/fijos/nuevo", data={
        "nombre": "Pepe", "tipo_id": ajeno["tipo"].id, "dia_semana": 1, "hora": 18, "desde": manana})
    assert db.session.scalars(db.select(Turno)).all() == [ajeno["turno"]]
    assert db.session.scalars(db.select(TurnoFijo)).all() == [ajeno["fijo"]]
    assert db.session.scalar(db.select(Cancha).filter_by(nombre="Colada")) is None


def test_horarios_y_ajustes_son_de_cada_uno(cliente, pepe, complejo):
    cliente.post("/admin/horarios/0/editar", data={"hora_apertura": 10, "hora_cierre": 20})
    assert "queda cerrado" in cliente.post("/admin/horarios/1/cerrar", follow_redirects=True).text
    cliente.post("/admin/ajustes/", data={"nombre": "Pepe FC", "whatsapp": ""})
    cliente.post("/admin/ajustes/reservas", data={"plazo_sena": 60, "horas_mover": 1,
                                                  "veces_mover": 2, "dias_reserva": 3})
    demo = {h.dia_semana: h.hora_apertura for h in db.session.scalars(
        db.select(HorarioAtencion).filter_by(complejo_id=complejo.id))}
    assert demo == {dia: 8 for dia in range(7)}
    assert (complejo.nombre, complejo.plazo_sena) == ("Complejo Demo", 15)
    assert (pepe.nombre, pepe.plazo_sena) == ("Pepe FC", 60)


def test_el_dueno_si_maneja_lo_suyo(cliente, pepe, manana):
    cliente.post("/admin/canchas/nueva", data={
        "nombre": "Cancha 2", "tipo_id": db.session.scalar(
            db.select(TipoCancha.id).filter_by(complejo_id=pepe.id))})
    nueva = db.session.scalar(db.select(Cancha).filter_by(nombre="Cancha 2", complejo_id=pepe.id))
    cliente.post("/admin/agenda/nuevo", data={
        "nombre": "Ana", "fecha": manana, "hora": "20:00", "cancha_id": nueva.id})
    assert "Ana" in cliente.get(f"/admin/agenda/?fecha={manana}").text


def test_sin_sesion_se_reserva_en_el_primero(cliente, pepe, ajeno):
    with cliente.session_transaction() as sesion:
        sesion.clear()
    pagina = cliente.get("/complejo-demo/").text
    assert "Complejo Demo" in pagina and "Fútbol 5" not in pagina


def test_los_fijos_se_generan_en_su_complejo(ajeno, pepe, manana):
    generar_fijos(fecha=manana)   # sin sesión: el primer complejo
    turno = db.session.scalar(db.select(Turno).where(Turno.turno_fijo_id == ajeno["fijo_id"]))
    assert db.session.get(Cancha, turno.cancha_id).complejo_id != pepe.id


def test_crear_complejo_y_su_admin(app):
    consola = app.test_cli_runner()
    assert consola.invoke(crear_complejo, ["La Redonda", "la-redonda"]).exit_code == 0
    salida = consola.invoke(crear_admin, ["ana", "--complejo", "la-redonda", "--password", "x"])
    assert "creado para La Redonda" in salida.output
    ana = db.session.scalar(db.select(Administrador).filter_by(usuario="ana"))
    assert ana.complejo.slug == "la-redonda"


@pytest.mark.parametrize("slug", ["complejo-demo", "admin", "La Redonda", "peña"])
def test_slugs_que_no_se_pueden_usar(app, slug):
    assert app.test_cli_runner().invoke(crear_complejo, ["Otro", slug]).exit_code == 1
    assert len(db.session.scalars(db.select(Complejo)).all()) == 1
