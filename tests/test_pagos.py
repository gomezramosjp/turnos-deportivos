from collections import defaultdict
from datetime import time

import pytest

from app import db
from app.cuentas_mp import guardar_cuenta
from app.models import Cancha, Complejo, EstadoTurno, TipoCancha, Turno
from app.pagos import confirmar_pago


class MPFalso:
    """Reemplaza al SDK de Mercado Pago, sin conexión. Una instancia por cuenta."""

    def __init__(self):
        self.pagos = []               # los que devuelve la búsqueda
        self.ordenes = []             # los datos con los que se creó cada link
        self.estado_orden = "created"

    def order(self):
        return OrdenesFalsas(self)

    def payment(self):
        return PagosFalsos(self)

    def pagar(self, estado="approved", codigo="ABCD2345"):
        self.pagos.append({"id": len(self.pagos) + 1, "status": estado,
                           "external_reference": codigo, "transaction_amount": 5000})


class OrdenesFalsas:
    def __init__(self, mp):
        self.mp = mp

    def create(self, datos):
        self.mp.ordenes.append(datos)
        return {"status": 201, "response": {"id": "ORD1", "checkout_url": "https://mp.falso/pagar"}}

    def get(self, id):
        if not self.mp.ordenes:
            return {"status": 404, "response": {"message": "not found"}}
        return {"status": 200, "response": {
            "id": id, "status": self.mp.estado_orden, "checkout_url": "https://mp.falso/pagar",
            "external_reference": self.mp.ordenes[-1]["external_reference"], "total_paid_amount": "5000.00"}}


class PagosFalsos:
    def __init__(self, mp):
        self.mp = mp

    def search(self, filtros):
        return {"response": {"results": [p for p in self.mp.pagos if not p.get("demorado")]}}

    def get(self, id):
        return {"response": next((p for p in self.mp.pagos if p["id"] == int(id)), {})}


@pytest.fixture
def cuentas(monkeypatch):
    """Una cuenta de MP falsa por token: {"token-demo": MPFalso, ...}"""
    cuentas = defaultdict(MPFalso)
    monkeypatch.setattr("app.cuentas_mp.mercadopago.SDK", lambda token: cuentas[token])
    return cuentas


@pytest.fixture
def mp(cuentas, complejo):
    """La cuenta falsa que conectó Complejo Demo."""
    guardar_cuenta(complejo.id, "token-demo").nombre = "demo@mp.com"
    db.session.commit()
    return cuentas["token-demo"]


@pytest.fixture
def turno(tipo, manana):
    """Un turno recién reservado, sin señar."""
    cancha = db.session.scalar(db.select(Cancha).where(Cancha.nombre == "Cancha 1"))
    turno = Turno(
        cancha_id=cancha.id, fecha=manana, hora_inicio=time(20),
        nombre_cliente="Juan", telefono_cliente="2644123456",
        codigo_reserva="ABCD2345", precio=20000, monto_sena=5000,
    )
    db.session.add(turno)
    db.session.commit()
    return turno

def test_si_no_pago_sigue_pendiente(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    confirmar_pago(turno)
    assert turno.estado == EstadoTurno.PENDIENTE_SENA
    assert turno.monto_pagado == 0


def test_la_sena_se_registra_una_sola_vez(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.pagar()
    confirmar_pago(turno)
    confirmar_pago(turno)             # MP puede notificar dos veces
    assert turno.estado == EstadoTurno.SENADO
    assert turno.monto_pagado == 5000


def test_tocar_pagar_dos_veces_usa_la_misma_orden(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    cliente.get("/reservar/pagar/ABCD2345")
    assert len(mp.ordenes) == 1


def test_si_ya_pago_no_se_le_cobra_de_nuevo(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.pagar()
    cliente.get("/reservar/pagar/ABCD2345")   # reintento desde una página desactualizada
    assert len(mp.ordenes) == 1
    assert turno.estado == EstadoTurno.SENADO


def test_el_link_se_crea_con_los_datos_del_turno(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    orden = mp.ordenes[0]
    assert orden["expiration_time"] in ("PT14M", "PT15M")   # el plazo de la seña
    assert orden["total_amount"] == orden["items"][0]["unit_price"] == "5000.00"
    assert "Complejo Demo" in orden["items"][0]["title"]
    assert orden["config"]["online"]["success_url"].endswith("/reservar/confirmado/ABCD2345?ok=1")


def test_si_la_orden_vencio_se_crea_otra(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.estado_orden = "canceled"
    cliente.get("/reservar/pagar/ABCD2345")
    assert len(mp.ordenes) == 2


def test_una_orden_procesada_registra_la_sena(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.estado_orden = "processed"
    cliente.get("/reservar/confirmado/ABCD2345")
    assert (turno.estado, turno.monto_pagado) == (EstadoTurno.SENADO, 5000)


@pytest.mark.parametrize("cuerpo", [{"type": "order", "data": {"external_reference": "ABCD2345"}}, {}])
def test_el_aviso_de_mp_registra_la_sena(mp, cliente, turno, cuerpo):
    cliente.get("/reservar/pagar/ABCD2345")
    cliente.post("/pagos/aviso?type=order&data.id=ORD1", json=cuerpo)
    assert turno.estado == EstadoTurno.PENDIENTE_SENA   # un aviso sin pago real no hace nada
    mp.pagar()
    for _ in range(2):                                  # MP puede avisar dos veces
        assert cliente.post("/pagos/aviso?type=order&data.id=ORD1", json=cuerpo).status_code == 200
    assert (turno.estado, turno.monto_pagado) == (EstadoTurno.SENADO, 5000)


def test_un_aviso_raro_no_rompe_nada(mp, cliente, turno):
    for cuerpo in ([], {"data": "x"}, {"data": {"external_reference": ["x"]}}):
        assert cliente.post("/pagos/aviso", json=cuerpo).status_code == 200
    assert cliente.post("/pagos/aviso", data="no es json").status_code == 200


def test_al_volver_se_consulta_el_pago_aunque_la_busqueda_no_lo_vea(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.pagar()
    mp.pagos[0]["demorado"] = True
    cliente.get("/reservar/confirmado/ABCD2345?payment_id=1")
    assert turno.estado == EstadoTurno.SENADO


def test_el_pago_de_otro_turno_no_sirve(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.pagar(codigo="OTRO2345")
    cliente.get("/reservar/confirmado/ABCD2345?payment_id=1")
    cliente.post("/pagos/aviso?type=order&data.id=ORD1", json={"data": {"external_reference": "ABCD2345"}})
    assert turno.estado == EstadoTurno.PENDIENTE_SENA


def test_un_pago_en_proceso_se_avisa_en_el_ticket(mp, cliente, turno):
    cliente.get("/reservar/pagar/ABCD2345")
    mp.pagar("in_process")
    assert "se está procesando" in cliente.get("/reservar/confirmado/ABCD2345").text


def test_cada_complejo_cobra_en_su_cuenta(mp, cuentas, cliente, turno, manana):
    pepe = Complejo(nombre="Pepe", slug="pepe")
    db.session.add(pepe)
    db.session.flush()
    f5 = TipoCancha(nombre="F5", precio_hora=20000, monto_sena=5000, complejo_id=pepe.id)
    db.session.add(f5)
    db.session.flush()
    cancha = Cancha(nombre="Cancha 1", tipo_id=f5.id, complejo_id=pepe.id)
    db.session.add(cancha)
    db.session.flush()
    suyo = Turno(cancha_id=cancha.id, fecha=manana, hora_inicio=time(20), nombre_cliente="Ana",
                 telefono_cliente="2644123456", codigo_reserva="PEPE2345", precio=20000, monto_sena=5000)
    db.session.add(suyo)
    db.session.commit()

    # Sin cuenta conectada no se cobra: nunca se usa la de otro complejo
    pagina = cliente.get("/reservar/confirmado/PEPE2345").text
    assert "/reservar/pagar/" not in pagina and "Comunicate con el complejo" in pagina
    assert cliente.get("/reservar/pagar/PEPE2345").location == "/reservar/confirmado/PEPE2345"
    assert mp.ordenes == []

    guardar_cuenta(pepe.id, "token-pepe")
    db.session.commit()
    cliente.get("/reservar/pagar/PEPE2345")
    assert len(cuentas["token-pepe"].ordenes) == 1 and mp.ordenes == []


def test_si_mp_rechaza_el_pago_el_cliente_ve_un_mensaje(mp, cliente, turno, monkeypatch):
    monkeypatch.setattr(OrdenesFalsas, "create", lambda self, datos: {"status": 401, "response": {}})
    pagina = cliente.get("/reservar/pagar/ABCD2345", follow_redirects=True).text
    assert "No pudimos abrir Mercado Pago" in pagina
