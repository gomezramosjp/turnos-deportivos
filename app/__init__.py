import os

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, url_for, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.orm import DeclarativeBase
from werkzeug.middleware.proxy_fix import ProxyFix




load_dotenv()


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")  
  



def create_app():
    app = Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
    db.init_app(app)
    migrate.init_app(app, db)
    app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
    app.config["MARCA"] = "Jugá de Local"   # el nombre de la plataforma: se cambia solo acá
    app.config["WHATSAPP_MARCA"] = os.environ.get("WHATSAPP_MARCA", "")   # para los dueños interesados
    app.config["MP_APP_ID"] = os.environ.get("MP_APP_ID", "")
    app.config["MP_CLIENT_SECRET"] = os.environ.get("MP_CLIENT_SECRET", "")
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)


    @app.errorhandler(429)
    def demasiados_pedidos(e):
        if request.endpoint in ("auth.login", "auth.cambiar_password"):
            flash("Demasiados intentos. Esperá un minuto y probá de nuevo.")
            return redirect(url_for(request.endpoint))
        flash("Hiciste muchas reservas seguidas. Probá de nuevo más tarde.")
        return redirect(url_for("reservas.elegir"))

    from app import models, pagos  # noqa: F401
    from app.comandos import conectar_mp, crear_admin, crear_complejo
    from app.agenda import bp as agenda_bp
    from app.ajustes import bp as ajustes_bp
    from app.auth import bp as auth_bp
    from app.canchas import bp as canchas_bp
    from app.cuentas_mp import bp as cuentas_mp_bp
    from app.direcciones import registrar_direcciones
    from app.horarios import bp as horarios_bp
    from app.empleados import bp as empleados_bp, frenar_empleado
    from app.fijos import bp as fijos_bp
    from app.tiempo import ahora_local
    from app.tipos import bp as tipos_bp
    from app.reservas import bp as reservas_bp
    from app.metricas import bp as metricas_bp
    
    
    app.register_blueprint(metricas_bp)
    app.register_blueprint(pagos.bp)
    app.register_blueprint(agenda_bp)
    app.register_blueprint(ajustes_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(canchas_bp)
    app.register_blueprint(cuentas_mp_bp)
    app.register_blueprint(horarios_bp)
    app.register_blueprint(empleados_bp)
    app.register_blueprint(fijos_bp)
    app.register_blueprint(tipos_bp)
    app.register_blueprint(reservas_bp)
    registrar_direcciones(app)
    app.before_request(frenar_empleado)
    login_manager.login_view = "auth.login"
    app.cli.add_command(crear_admin)
    app.cli.add_command(crear_complejo)
    app.cli.add_command(conectar_mp)

    @app.route("/")
    def inicio():
        """La portada de la marca, para dueños. Los jugadores entran a /su-complejo/."""
        demo = db.session.scalar(db.select(models.Complejo).filter_by(slug="complejo-demo"))
        return render_template("portada.html", whatsapp=app.config["WHATSAPP_MARCA"], demo=demo)

    @app.template_filter("pesos")
    def pesos(valor):
        return "$" + f"{valor:,.0f}".replace(",", ".")

    @app.context_processor
    def datos_globales():
        return {"anio": ahora_local().year, "marca": app.config["MARCA"],
                "complejo": models.Complejo.actual()}

    return app