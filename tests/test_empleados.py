"""El empleado entra a la agenda y los fijos, y a nada más."""
from datetime import datetime, time

import pytest
from flask import g
from werkzeug.security import generate_password_hash

from app import db, panel
from app.codigos import generar_codigo
from app.models import Administrador, Cancha, Complejo, EstadoTurno, TipoCancha, Turno
from app.tiempo import ZONA_HORARIA


@pytest.fixture
def empleado(cliente, complejo):
    """El cliente HTTP, con la sesión de un empleado iniciada."""
    db.session.add(Administrador(usuario="lucas", password_hash=generate_password_hash("clave1234"),
                                 complejo_id=complejo.id, es_empleado=True))
    db.session.commit()
    cliente.post("/login", data={"usuario": "lucas", "password": "clave1234"})
    return cliente


def crear(cliente, usuario="lucas", password="clave1234"):
    return cliente.post("/admin/empleados/nuevo", follow_redirects=True,
                        data={"usuario": usuario, "password": password})


def buscar(usuario):
    return db.session.scalar(db.select(Administrador).filter_by(usuario=usuario))


def test_el_dueno_crea_un_empleado_que_puede_ingresar(app, admin, tipo):
    assert "ya puede ingresar" in crear(admin, usuario=" Lucas ").text
    assert buscar("lucas").es_empleado
    otro = app.test_client()
    pagina = otro.post("/login", data={"usuario": "lucas", "password": "clave1234"},
                       follow_redirects=True).text
    assert "turnos hoy" in pagina and "Métricas" not in pagina and "Mi complejo" not in pagina


@pytest.mark.parametrize("datos", [
    {"usuario": "lu"}, {"usuario": "lucas perez"}, {"usuario": "<b>lucas"}, {"usuario": "x" * 31},
    {"password": "corta"}, {"usuario": "admin"},   # admin ya existe
])
def test_datos_invalidos_no_crean_nada(admin, datos):
    crear(admin, **datos)
    assert db.session.scalar(db.select(db.func.count()).select_from(Administrador)) == 1
    assert not buscar("admin").es_empleado


def test_el_empleado_entra_solo_a_lo_suyo(app, empleado, tipo):
    """Recorre todas las páginas de /admin: también cubre las que se agreguen después."""
    abiertas, cerradas = set(), set()
    for ruta in app.url_map.iter_rules():
        if not ruta.rule.startswith("/admin"):
            continue
        url = ruta.rule
        for nombre in ruta.arguments:
            url = url.replace(f"<int:{nombre}>", "1")
        for metodo in ruta.methods & {"GET", "POST"}:
            respuesta = empleado.open(url, method=metodo)
            frenado = respuesta.status_code == 302 and respuesta.location == "/admin"
            (cerradas if frenado else abiertas).add(ruta.endpoint)
    assert {e.split(".")[0] for e in abiertas - {"auth.panel"}} == {"agenda", "fijos"}
    assert {"metricas.ver", "metricas.excel", "metricas.pdf", "tipos.listar", "ajustes.cobros",
            "empleados.nuevo", "empleados.borrar", "auth.cambiar_password",
            "cuentas_mp.desconectar"} <= cerradas


def test_el_empleado_no_puede_crear_usuarios(empleado):
    crear(empleado, usuario="otro")
    assert buscar("otro") is None


def test_al_borrarlo_se_cierra_su_sesion(app, empleado, complejo):
    assert empleado.get("/admin/agenda/").status_code == 200
    db.session.add(Administrador(usuario="ana", password_hash=generate_password_hash("clave1234"),
                                 complejo_id=complejo.id))
    db.session.commit()
    duena = app.test_client()
    duena.post("/login", data={"usuario": "ana", "password": "clave1234"})
    duena.post(f"/admin/empleados/{buscar('lucas').id}/borrar")
    assert buscar("lucas") is None
    g.pop("_login_user")   # en los tests g no se vacía solo, y recuerda al último usuario
    assert "/login" in empleado.get("/admin/agenda/").location


def test_no_se_borra_a_un_dueno(admin):
    admin.post(f"/admin/empleados/{buscar('admin').id}/borrar")
    assert buscar("admin") is not None


def test_el_listado_muestra_solo_los_del_complejo(admin):
    otro = Complejo(nombre="Otro", slug="otro")
    db.session.add(otro)
    db.session.flush()
    db.session.add(Administrador(usuario="ajeno", password_hash="x", complejo_id=otro.id, es_empleado=True))
    db.session.commit()
    crear(admin)
    pagina = admin.get("/admin/empleados/").text
    assert "lucas" in pagina and "ajeno" not in pagina and "<strong>admin</strong>" not in pagina


@pytest.fixture
def las_20(monkeypatch):
    """Para el panel son las 20:30 de hoy."""
    ahora = datetime.now(ZONA_HORARIA).replace(hour=20, minute=30)
    monkeypatch.setattr(panel, "ahora_local", lambda: ahora)
    return ahora


def reservar(tipo, fecha, hora, nombre, pagado=5000, estado=EstadoTurno.SENADO):
    cancha = db.session.scalar(db.select(Cancha).filter_by(tipo_id=tipo.id).order_by(Cancha.id))
    turno = Turno(cancha_id=cancha.id, fecha=fecha, hora_inicio=time(hora), nombre_cliente=nombre,
                  telefono_cliente="2644123456", codigo_reserva=generar_codigo(),
                  precio=20000, monto_sena=5000, monto_pagado=pagado, estado=estado)
    db.session.add(turno)
    db.session.commit()
    return turno


def test_el_empleado_ve_los_proximos_turnos(empleado, tipo, las_20):
    hoy = las_20.date()
    reservar(tipo, hoy, 19, "Terminado")
    reservar(tipo, hoy, 22, "Beto", pagado=20000, estado=EstadoTurno.PAGADO)
    ana = reservar(tipo, hoy, 20, "Ana")
    reservar(tipo, hoy, 21, "Cancelado", estado=EstadoTurno.CANCELADO)
    pagina = empleado.get("/admin").text
    assert "Terminado" not in pagina and "Cancelado" not in pagina
    assert pagina.index("Ana") < pagina.index("Beto")   # por hora
    assert "Falta $15.000" in pagina and "Pagado" in pagina
    assert f"tipo_id={tipo.id}&amp;abrir={ana.id}" in pagina
    assert "más en la agenda" not in pagina


def test_muestra_cinco_y_avisa_cuantos_quedan(empleado, tipo, las_20, monkeypatch):
    monkeypatch.setattr(panel, "ahora_local", lambda: las_20.replace(hour=14))
    for hora in range(14, 21):
        reservar(tipo, las_20.date(), hora, f"Cliente {hora}")
    pagina = empleado.get("/admin").text
    assert "Cliente 18" in pagina and "Cliente 19" not in pagina
    assert "Y 2 más en la agenda" in pagina


def test_no_muestra_turnos_de_otro_complejo(empleado, tipo, las_20):
    otro = Complejo(nombre="Otro", slug="otro")
    db.session.add(otro)
    db.session.flush()
    ajeno = TipoCancha(nombre="Fútbol 5", precio_hora=1, monto_sena=1, complejo_id=otro.id)
    db.session.add(ajeno)
    db.session.flush()
    db.session.add(Cancha(nombre="Ajena", tipo_id=ajeno.id, complejo_id=otro.id))
    reservar(ajeno, las_20.date(), 21, "Ajeno")
    pagina = empleado.get("/admin").text
    assert "Ajeno" not in pagina and "No quedan turnos para hoy." in pagina


def test_el_dueno_no_ve_la_lista(admin, tipo):
    assert "Próximos turnos" not in admin.get("/admin").text
