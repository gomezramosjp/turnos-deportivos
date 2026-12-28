"""El aviso sobre el uso del nombre y el celular."""
from app import db
from app.models import Complejo


def test_el_aviso_se_ve_antes_del_boton_de_reservar(cliente, tipo, manana):
    pagina = cliente.get(f"/complejo-demo/nuevo?tipo_id={tipo.id}&fecha={manana}&hora=20:00").text
    assert pagina.index('href="/complejo-demo/datos"') < pagina.index(">Reservar</button>")


def test_cada_complejo_figura_como_responsable(cliente, complejo):
    complejo.whatsapp, complejo.direccion = "5492641112222", "Mitre 1234"
    db.session.add(Complejo(nombre="Pepe FC", slug="pepe"))
    db.session.commit()
    demo, pepe = cliente.get("/complejo-demo/datos").text, cliente.get("/pepe/datos").text
    assert "<strong>Complejo Demo</strong>" in demo
    assert "https://wa.me/5492641112222" in demo and "Mitre 1234" in demo
    assert "<strong>Pepe FC</strong>" in pepe and "Complejo Demo" not in pepe
    assert "wa.me" not in pepe   # sin WhatsApp cargado no queda un link roto
