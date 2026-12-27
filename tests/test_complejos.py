"""Varios complejos en la misma base."""
import pytest
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import Cancha, Complejo, HorarioAtencion, TipoCancha


def test_dos_complejos_repiten_nombres_y_dias(tipo):
    otro = Complejo(nombre="Otro", slug="otro")
    db.session.add(otro)
    db.session.flush()
    f5 = TipoCancha(nombre="Fútbol 5", precio_hora=30000, monto_sena=9000, complejo_id=otro.id)
    db.session.add(f5)
    db.session.flush()
    db.session.add(Cancha(nombre="Cancha 1", tipo_id=f5.id, complejo_id=otro.id))
    db.session.add(HorarioAtencion(dia_semana=0, hora_apertura=10, hora_cierre=22, complejo_id=otro.id))
    db.session.commit()   # no lanza IntegrityError
    assert len(db.session.scalars(db.select(Cancha).filter_by(nombre="Cancha 1")).all()) == 2


def test_un_complejo_no_repite_canchas(tipo, complejo):
    db.session.add(Cancha(nombre="Cancha 1", tipo_id=tipo.id, complejo_id=complejo.id))
    with pytest.raises(IntegrityError):
        db.session.commit()


@pytest.mark.parametrize("slug", ["", "La Cancha", "peña", "-pepe", "a--b", "admin/x"])
def test_slug_invalido(slug):
    db.session.add(Complejo(nombre="Pepe", slug=slug))
    with pytest.raises(IntegrityError):
        db.session.commit()
