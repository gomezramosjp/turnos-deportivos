from app import db
from app.models import Turno


def test_reservar_crea_un_turno(cliente, tipo, manana):
    cliente.post(
        f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
        data={"nombre": "Juan", "telefono": "2644123456"},
    )

    turnos = db.session.scalars(db.select(Turno)).all()
    assert len(turnos) == 1
    assert turnos[0].nombre_cliente == "Juan"

def reservar(app, tipo, fecha, telefono):
    """Reserva a las 20 desde un navegador nuevo."""
    app.test_client().post(
        f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={fecha}&hora=20:00",
        data={"nombre": "Juan", "telefono": telefono},
    )


def test_dos_clientes_van_a_canchas_distintas(app, tipo, manana):
    reservar(app, tipo, manana, "2644123456")
    reservar(app, tipo, manana, "2644123457")

    turnos = db.session.scalars(db.select(Turno)).all()
    assert len(turnos) == 2
    assert turnos[0].cancha_id != turnos[1].cancha_id


def test_sin_canchas_libres_no_reserva(app, tipo, manana):
    reservar(app, tipo, manana, "2644123456")
    reservar(app, tipo, manana, "2644123457")
    reservar(app, tipo, manana, "2644123458")   # solo hay 2 canchas

    turnos = db.session.scalars(db.select(Turno)).all()
    assert len(turnos) == 2


def test_la_portada_recuerda_el_turno_en_ese_navegador(app, cliente, tipo, manana):
    respuesta = cliente.post(
        f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
        data={"nombre": "Juan", "telefono": "2644123456"},
    )
    assert "Expires=" in respuesta.headers["Set-Cookie"]   # sobrevive al cierre del navegador
    codigo = db.session.scalar(db.select(Turno.codigo_reserva))
    assert codigo in cliente.get("/complejo-demo/").text
    assert codigo in cliente.get("/complejo-demo/cancelar").text         # "¿Ya reservaste?"
    assert codigo not in app.test_client().get("/complejo-demo/").text   # otro navegador
    assert codigo not in app.test_client().get("/complejo-demo/cancelar").text


def test_la_portada_no_muestra_un_turno_cancelado(cliente, tipo, manana):
    cliente.post(
        f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
        data={"nombre": "Juan", "telefono": "2644123456"},
    )
    codigo = db.session.scalar(db.select(Turno.codigo_reserva))
    cliente.post(f"/complejo-demo/cancelar?codigo={codigo}")
    assert codigo not in cliente.get("/complejo-demo/").text


def test_un_error_no_borra_lo_que_ya_se_escribio(cliente, tipo, manana):
    pagina = cliente.post(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
                          data={"nombre": "Martín Gómez", "telefono": "123"}).text
    assert "Celular inválido" in pagina
    assert 'value="Martín Gómez"' in pagina and 'value="123"' in pagina


def test_al_volver_atras_se_ve_el_turno_pendiente(cliente, tipo, manana):
    """El navegador no guarda copia de los horarios: los pide de nuevo y aparece el turno."""
    horarios = f"/complejo-demo/?tipo_id={tipo.id}&fecha={manana}"
    antes = cliente.get(horarios)
    assert antes.headers["Cache-Control"] == "no-store"
    assert "mi-turno" not in antes.text

    cliente.post(
        f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00",
        data={"nombre": "Juan", "telefono": "2644123456"},
    )
    assert "mi-turno" in cliente.get(horarios).text
