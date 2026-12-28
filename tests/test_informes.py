"""El Excel y el PDF de las métricas."""
from datetime import date, time
from io import BytesIO
from zipfile import ZipFile

import pytest

from app import db
from app.metricas import calcular, turnos_del_mes
from app.models import Administrador, Cancha, Complejo, EstadoTurno, TipoCancha, Turno

URL = "/admin/metricas"


def turno(cancha, dia, hora, codigo, **datos):
    """Un turno de marzo de 2026, pagado salvo que se pida otra cosa."""
    datos = {"nombre_cliente": "Juan", "telefono_cliente": "2644123456", "precio": 20000,
             "monto_sena": 5000, "monto_pagado": 20000, "estado": EstadoTurno.PAGADO, **datos}
    fila = Turno(cancha_id=cancha.id, fecha=date(2026, 3, dia), hora_inicio=time(hora),
                 codigo_reserva=codigo, **datos)
    db.session.add(fila)
    db.session.commit()
    return fila


@pytest.fixture
def cancha(tipo):
    return db.session.scalar(db.select(Cancha).filter_by(nombre="Cancha 1"))


def textos(respuesta):
    """Todo el contenido del Excel: un .xlsx es un zip con archivos XML."""
    with ZipFile(BytesIO(respuesta.data)) as libro:
        return "".join(libro.read(n).decode() for n in libro.namelist() if n.endswith(".xml"))


@pytest.mark.parametrize("formato, comienzo", [("excel", b"PK"), ("pdf", b"%PDF")])
def test_se_descargan(admin, cancha, formato, comienzo):
    turno(cancha, 5, 20, "AAAA1111")
    respuesta = admin.get(f"{URL}/{formato}?mes=2026-03&tipo_id={cancha.tipo_id}")
    assert respuesta.data.startswith(comienzo)
    extension = {"excel": "xlsx", "pdf": "pdf"}[formato]
    assert (f"metricas-complejo-demo-2026-03-futbol-5.{extension}"
            in respuesta.headers["Content-Disposition"])


@pytest.mark.parametrize("formato", ["excel", "pdf"])
def test_hay_que_iniciar_sesion(cliente, tipo, formato):
    assert "/login" in cliente.get(f"{URL}/{formato}").location


@pytest.mark.parametrize("formato", ["excel", "pdf"])
def test_un_complejo_sin_cargar_no_falla(admin, formato):
    assert admin.get(f"{URL}/{formato}").status_code == 200
    assert admin.get(f"{URL}/{formato}?mes=cualquiera&tipo_id=999").status_code == 200


@pytest.mark.parametrize("formato", ["excel", "pdf"])
def test_nombres_raros_no_lo_rompen(admin, complejo, cancha, formato):
    complejo.nombre = "La Cancha ⚽ de Ñato"
    turno(cancha, 5, 20, "AAAA1111", nombre_cliente="=1+1 😀")
    assert admin.get(f"{URL}/{formato}?mes=2026-03").status_code == 200


def test_un_nombre_no_se_vuelve_formula(admin, cancha):
    turno(cancha, 5, 20, "AAAA1111", nombre_cliente="=HOLA(1)")
    contenido = textos(admin.get(f"{URL}/excel?mes=2026-03"))
    assert "=HOLA(1)" in contenido and "<f>HOLA(1)" not in contenido


def test_la_planilla_trae_solo_los_turnos_del_mes_y_del_tipo(app, complejo, cancha):
    f7 = TipoCancha(nombre="Fútbol 7", precio_hora=30000, monto_sena=5000, complejo_id=complejo.id)
    db.session.add(f7)
    db.session.flush()
    otra = Cancha(nombre="Cancha 7", tipo_id=f7.id, complejo_id=complejo.id)
    db.session.add(otra)
    db.session.commit()
    turno(cancha, 6, 21, "AAAA1111")
    turno(cancha, 5, 20, "BBBB2222", estado=EstadoTurno.CANCELADO, motivo_cancelacion="vencido")
    turno(otra, 5, 20, "CCCC3333")

    def codigos(direccion):
        with app.test_request_context(direccion):
            return [t.codigo_reserva for t, _ in turnos_del_mes(calcular())]

    assert codigos("/?mes=2026-03") == ["BBBB2222", "CCCC3333", "AAAA1111"]
    assert codigos(f"/?mes=2026-03&tipo_id={f7.id}") == ["CCCC3333"]
    assert codigos("/?mes=2026-04") == []


def test_el_excel_trae_los_mismos_totales_que_la_pagina(admin, cancha):
    turno(cancha, 5, 20, "AAAA1111", monto_pagado=5000, estado=EstadoTurno.SENADO)
    turno(cancha, 6, 20, "BBBB2222")
    turno(cancha, 7, 20, "CCCC3333", monto_pagado=5000, estado=EstadoTurno.CANCELADO)
    html = admin.get(f"{URL}/?mes=2026-03").text
    assert "$30.000" in html and "$15.000" in html          # cobrado y por cobrar
    with ZipFile(BytesIO(admin.get(f"{URL}/excel?mes=2026-03").data)) as libro:
        resumen = libro.read("xl/worksheets/sheet1.xml").decode()
    assert "<v>30000.0</v>" in resumen and "<v>15000.0</v>" in resumen


def test_no_muestra_turnos_de_otro_complejo(cliente, cancha):
    turno(cancha, 5, 20, "AAAA1111", nombre_cliente="Cliente Ajeno")
    vecino = Complejo(nombre="El Vecino", slug="el-vecino")
    db.session.add(vecino)
    db.session.flush()
    dueno = Administrador(usuario="vecino", password_hash="x", complejo_id=vecino.id)
    db.session.add(dueno)
    db.session.commit()
    with cliente.session_transaction() as sesion:
        sesion["_user_id"] = str(dueno.id)
    respuesta = cliente.get(f"{URL}/excel?mes=2026-03&tipo_id={cancha.tipo_id}")
    assert "Cliente Ajeno" not in textos(respuesta) and "El Vecino" in textos(respuesta)


def test_la_pagina_lleva_a_las_descargas(admin, cancha):
    html = admin.get(f"{URL}/?mes=2026-03&tipo_id={cancha.tipo_id}").text
    for formato in ("excel", "pdf"):
        assert f"{URL}/{formato}?mes=2026-03&amp;tipo_id={cancha.tipo_id}" in html
