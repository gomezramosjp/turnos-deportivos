"""El panel: muestra el día de hoy y llega a todas las secciones."""
from datetime import time

import pytest

from app import db
from app.codigos import generar_codigo
from app.models import Cancha, Complejo, EstadoTurno, HorarioAtencion, TipoCancha, Turno
from app.tiempo import ahora_local


def reservar(tipo, hora, estado=EstadoTurno.SENADO):
    cancha = db.session.scalar(db.select(Cancha).filter_by(tipo_id=tipo.id).order_by(Cancha.id))
    db.session.add(Turno(
        cancha_id=cancha.id, fecha=ahora_local().date(), hora_inicio=time(hora),
        nombre_cliente="Ana", telefono_cliente="2644123456", codigo_reserva=generar_codigo(),
        precio=20000, monto_sena=5000, estado=estado))
    db.session.commit()


def test_cuenta_los_turnos_de_hoy_sin_los_cancelados(admin, tipo):
    reservar(tipo, 20)
    reservar(tipo, 21)
    reservar(tipo, 22, EstadoTurno.CANCELADO)
    pagina = admin.get("/admin").text
    assert "<strong>2</strong> turnos hoy" in pagina
    assert pagina.count('class="ocupada"') == 2


def test_muestra_la_cancha_de_baja_si_tiene_turnos(admin, tipo):
    reservar(tipo, 20)
    db.session.execute(db.update(Cancha).values(activa=False))
    db.session.commit()
    assert admin.get("/admin").text.count('class="ocupada"') == 1


def test_no_cuenta_los_turnos_de_otro_complejo(admin, tipo):
    otro = Complejo(nombre="Otro", slug="otro")
    db.session.add(otro)
    db.session.flush()
    ajeno = TipoCancha(nombre="Fútbol 5", precio_hora=1, monto_sena=1, complejo_id=otro.id)
    db.session.add(ajeno)
    db.session.flush()
    db.session.add(Cancha(nombre="Ajena", tipo_id=ajeno.id, complejo_id=otro.id))
    reservar(ajeno, 20)
    pagina = admin.get("/admin").text
    assert "<strong>0</strong> turnos hoy" in pagina
    assert 'class="ocupada"' not in pagina


def test_complejo_recien_creado(admin):
    """Sin canchas ni horarios el panel abre igual."""
    respuesta = admin.get("/admin")
    assert respuesta.status_code == 200
    assert "<strong>0</strong> turnos hoy" in respuesta.text


def test_dia_cerrado(admin, tipo):
    db.session.execute(db.delete(HorarioAtencion))
    db.session.commit()
    assert "Hoy el complejo está cerrado." in admin.get("/admin").text


@pytest.mark.parametrize("ruta", [
    "agenda/", "fijos/", "metricas/", "canchas/", "tipos/", "horarios/", "ajustes/", "qr", "empleados/", "password",
])
def test_se_llega_a_todas_las_secciones(admin, tipo, ruta):
    """Una vez desde el menú y otra desde el panel."""
    assert admin.get("/admin").text.count(f'href="/admin/{ruta}"') >= 2
