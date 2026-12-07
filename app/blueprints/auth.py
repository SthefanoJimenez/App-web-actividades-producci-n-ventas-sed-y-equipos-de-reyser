"""PT-01 Inicio de sesión (CU-01)."""
from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..audit import registrar_bitacora
from ..extensions import db
from ..models import Usuario

bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.inicio"))
    error = None
    if request.method == "POST":
        nombre = (request.form.get("usuario") or "").strip()
        clave = request.form.get("contrasena") or ""
        u = Usuario.query.filter(db.func.lower(Usuario.usuario) == nombre.lower()).first()
        if u and u.estado and u.check_password(clave):
            login_user(u, remember=bool(request.form.get("recordar")))
            u.ultimo_acceso = datetime.now()
            registrar_bitacora("LOGIN", "usuario", u.id_usuario)
            db.session.commit()
            destino = request.args.get("next")
            if not destino or urlparse(destino).netloc or not destino.startswith("/"):
                destino = url_for("main.inicio")
            return redirect(destino)
        # Mensaje genérico: no revela cuál de los dos datos falló.
        error = "Usuario o contraseña incorrectos."
    return render_template("auth/login.html", error=error)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    registrar_bitacora("LOGOUT", "usuario", current_user.id_usuario)
    db.session.commit()
    logout_user()
    flash("Sesión cerrada.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/recuperar")
def recuperar():
    return render_template("auth/recuperar.html")


@bp.route("/perfil/clave", methods=["GET", "POST"])
@login_required
def cambiar_clave():
    if request.method == "POST":
        actual = request.form.get("actual") or ""
        nueva = request.form.get("nueva") or ""
        repetir = request.form.get("repetir") or ""
        if not current_user.check_password(actual):
            flash("La contraseña actual no es correcta.", "danger")
        elif len(nueva) < 8:
            flash("La nueva contraseña debe tener al menos 8 caracteres.", "danger")
        elif nueva != repetir:
            flash("Las contraseñas no coinciden.", "danger")
        else:
            current_user.set_password(nueva)
            db.session.commit()
            flash("Contraseña actualizada.", "success")
            return redirect(url_for("main.inicio"))
    return render_template("auth/cambiar_clave.html")
