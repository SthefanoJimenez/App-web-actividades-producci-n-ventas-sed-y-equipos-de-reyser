"""Plataforma web de registro de actividades, evidencias y producción
del área de SED y Equipos — REYSER Ingenieros S.R.L."""
import os
from decimal import Decimal

from dotenv import load_dotenv
from flask import Flask, render_template

load_dotenv()

from .config import Config  # noqa: E402  (después de load_dotenv)
from .extensions import csrf, db, login_manager  # noqa: E402


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError(
            "Falta la variable DATABASE_URL. Copie .env.example a .env y pegue la "
            "cadena de conexión de su proyecto en Neon.")

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import models  # noqa: F401
    from .audit import init_audit
    init_audit(app)

    @login_manager.user_loader
    def cargar_usuario(uid):
        return db.session.get(models.Usuario, int(uid))

    from .blueprints import admin, api, auth, campo, consulta, indicadores, main, produccion, revision
    for bp in (auth.bp, main.bp, campo.bp, revision.bp, consulta.bp, produccion.bp,
               indicadores.bp, admin.bp, api.bp):
        app.register_blueprint(bp)

    _registrar_plantillas(app)
    _registrar_errores(app)

    from .cli import registrar_comandos
    registrar_comandos(app)
    return app


def _registrar_plantillas(app):
    from .models import (ESTADO_ACTIVIDAD_ETIQUETA, ESTADO_EXPEDIENTE_ETIQUETA,
                         ESTADO_ORDEN_ETIQUETA)
    from .permisos import puede
    from .services.util import periodo_texto

    @app.context_processor
    def contexto():
        return {"puede": puede, "cfg": app.config}

    @app.template_filter("fecha")
    def f_fecha(v, fmt="%d/%m/%Y"):
        return v.strftime(fmt) if v else "—"

    @app.template_filter("fechahora")
    def f_fechahora(v):
        return v.strftime("%d/%m/%Y %H:%M") if v else "—"

    @app.template_filter("hora")
    def f_hora(v):
        return v.strftime("%H:%M") if v else "—"

    @app.template_filter("dtlocal")
    def f_dtlocal(v):
        return v.strftime("%Y-%m-%dT%H:%M") if v else ""

    @app.template_filter("soles")
    def f_soles(v):
        v = Decimal(v or 0)
        return "S/ " + f"{v:,.2f}"

    @app.template_filter("num")
    def f_num(v, dec=2):
        if v is None:
            return "—"
        return f"{Decimal(v):,.{dec}f}"

    @app.template_filter("periodo")
    def f_periodo(p):
        return periodo_texto(p) if p else "—"

    def _badge(mapa, estado):
        texto, color = mapa.get(estado, (estado, "secondary"))
        return f'<span class="badge-estado badge-{color}">{texto}</span>'

    from markupsafe import Markup

    @app.template_filter("estado_act")
    def f_estado_act(e):
        return Markup(_badge(ESTADO_ACTIVIDAD_ETIQUETA, e))

    @app.template_filter("estado_om")
    def f_estado_om(e):
        return Markup(_badge(ESTADO_ORDEN_ETIQUETA, e))

    @app.template_filter("estado_exp")
    def f_estado_exp(e):
        return Markup(_badge(ESTADO_EXPEDIENTE_ETIQUETA, e))


def _registrar_errores(app):
    from flask_wtf.csrf import CSRFError

    @app.errorhandler(403)
    def e403(_):
        return render_template("errors/error.html", codigo=403,
                               mensaje="Su perfil no tiene acceso a esta función."), 403

    @app.errorhandler(404)
    def e404(_):
        return render_template("errors/error.html", codigo=404,
                               mensaje="La página o el registro solicitado no existe."), 404

    @app.errorhandler(413)
    def e413(_):
        return render_template("errors/error.html", codigo=413,
                               mensaje="El archivo supera el tamaño máximo permitido."), 413

    @app.errorhandler(CSRFError)
    def ecsrf(_):
        return render_template("errors/error.html", codigo=400,
                               mensaje="La sesión del formulario expiró. Vuelva a intentarlo."), 400

    @app.errorhandler(500)
    def e500(_):
        db.session.rollback()
        return render_template("errors/error.html", codigo=500,
                               mensaje="Ocurrió un error inesperado. Intente nuevamente."), 500
