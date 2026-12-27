"""Consultas limitadas al complejo actual: un dueño nunca ve lo de otro."""
from app import db
from app.models import Cancha, Complejo, TipoCancha, Turno, TurnoFijo


def es_propio(modelo):
    """Condición para el where: solo las filas del complejo actual."""
    complejo_id = Complejo.actual().id
    # Turnos y fijos no guardan el complejo: llegan por su cancha o su tipo
    if modelo is Turno:
        return Turno.cancha_id.in_(
            db.select(Cancha.id).where(Cancha.complejo_id == complejo_id))
    if modelo is TurnoFijo:
        return TurnoFijo.tipo_id.in_(
            db.select(TipoCancha.id).where(TipoCancha.complejo_id == complejo_id))
    return modelo.complejo_id == complejo_id


def propios(modelo):
    """Un select del modelo, solo con las filas del complejo actual."""
    return db.select(modelo).where(es_propio(modelo))


def buscar_propio(modelo, id):
    """La fila con ese id, o None si no existe o es de otro complejo."""
    return db.session.scalar(propios(modelo).where(modelo.id == id))


def propio_o_404(modelo, id):
    """Como get_or_404, pero lo de otro complejo también da 404."""
    return db.first_or_404(propios(modelo).where(modelo.id == id))
