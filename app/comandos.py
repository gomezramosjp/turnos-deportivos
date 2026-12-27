import re

import click
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app import db
from app.cuentas_mp import guardar_cuenta, nombre_de_cuenta
from app.models import Administrador, Complejo

# Direcciones que ya usa la app: ningún complejo puede tenerlas
RESERVADOS = {"admin", "login", "logout", "pagos", "reservar", "static"}


@click.command("crear-complejo")
@click.argument("nombre")
@click.argument("slug")
def crear_complejo(nombre, slug):
    """Da de alta un complejo. SLUG es su dirección, por ejemplo la-redonda."""
    if not 2 <= len(nombre) <= 40:
        raise click.ClickException("El nombre tiene que tener de 2 a 40 letras.")
    if len(slug) > 40 or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
        raise click.ClickException("El slug lleva minúsculas sin acento, números y guiones.")
    if slug in RESERVADOS:
        raise click.ClickException(f"'{slug}' es una dirección de la app. Elegí otro slug.")
    db.session.add(Complejo(nombre=nombre, slug=slug))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise click.ClickException(f"Ya hay un complejo con el slug '{slug}'.")
    click.echo(f"Complejo '{nombre}' creado. Su página es /{slug}/")


@click.command("crear-admin")
@click.argument("usuario")
@click.option("--complejo", "slug", default="complejo-demo", show_default=True,
              help="Slug del complejo que administra.")
@click.password_option()
def crear_admin(usuario, slug, password):
    """Crea un administrador con la contraseña hasheada."""
    complejo = db.session.scalar(db.select(Complejo).filter_by(slug=slug))
    if complejo is None:
        raise click.ClickException(f"No hay ningún complejo con el slug '{slug}'.")
    existe = db.session.scalar(db.select(Administrador).filter_by(usuario=usuario))
    if existe:
        raise click.ClickException(f"Ya existe el admin '{usuario}'.")
    admin = Administrador(usuario=usuario, password_hash=generate_password_hash(password),
                          complejo_id=complejo.id)
    db.session.add(admin)
    db.session.commit()
    click.echo(f"Admin '{usuario}' creado para {complejo.nombre}.")


@click.command("conectar-mp")
@click.argument("slug")
@click.option("--token", prompt="Access Token", hide_input=True)
def conectar_mp(slug, token):
    """Conecta a mano una cuenta de Mercado Pago. Sirve para probar en localhost."""
    complejo = db.session.scalar(db.select(Complejo).filter_by(slug=slug))
    if complejo is None:
        raise click.ClickException(f"No hay ningún complejo con el slug '{slug}'.")
    nombre = nombre_de_cuenta(token)
    if not nombre:
        raise click.ClickException("Mercado Pago no reconoce ese Access Token.")
    guardar_cuenta(complejo.id, token).nombre = nombre
    db.session.commit()
    click.echo(f"{complejo.nombre} cobra en la cuenta {nombre}.")
