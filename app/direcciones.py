"""Qué complejo corresponde a cada dirección: /complejo-demo/, /la-cancha-de-pepe/..."""
from flask import g

from app import db
from app.models import Cancha, Complejo, Turno


def registrar_direcciones(app):
    @app.url_value_preprocessor
    def leer_complejo(endpoint, valores):
        """Antes de cada página: guarda en g el complejo de la dirección, si tiene uno."""
        g.complejo = None
        if valores and "slug" in valores:
            # pop: la vista no recibe el slug, usa Complejo.actual()
            slug = valores.pop("slug").lower()
            g.complejo = db.first_or_404(db.select(Complejo).filter_by(slug=slug))
        elif valores and "codigo" in valores:
            # Los links de un turno no llevan el slug: el complejo sale de su cancha
            g.complejo = db.session.scalar(
                db.select(Complejo)
                .join(Cancha, Cancha.complejo_id == Complejo.id)
                .join(Turno, Turno.cancha_id == Cancha.id)
                .where(Turno.codigo_reserva == valores["codigo"]))

    @app.url_defaults
    def completar_slug(endpoint, valores):
        """url_for completa solo el slug: los templates no tienen que pasarlo."""
        if "slug" not in valores and app.url_map.is_endpoint_expecting(endpoint, "slug"):
            valores["slug"] = Complejo.actual().slug
