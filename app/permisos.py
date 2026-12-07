"""Matriz de permisos por perfil (Tabla 23 del informe)."""
from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from .models import ROL_ADMIN, ROL_CONSULTA, ROL_JEFE, ROL_OFICINA, ROL_TECNICO

TODOS = {ROL_ADMIN, ROL_JEFE, ROL_TECNICO, ROL_OFICINA, ROL_CONSULTA}

PERMISOS = {
    "usuarios": {ROL_ADMIN},
    "catalogos": {ROL_ADMIN, ROL_OFICINA},
    "ordenes": {ROL_ADMIN, ROL_JEFE},
    "registro": {ROL_TECNICO},          # registrar actividad, evidencias, materiales y enviar
    "revision": {ROL_ADMIN, ROL_JEFE},  # aprobar u observar
    "valorizacion": {ROL_JEFE, ROL_OFICINA},  # valorizar y consolidar
    "exportar": {ROL_JEFE, ROL_OFICINA},
    "consulta": TODOS,
    "indicadores": {ROL_ADMIN, ROL_JEFE, ROL_OFICINA, ROL_CONSULTA},
    "bitacora": {ROL_ADMIN},
}


def puede(funcion: str, usuario=None) -> bool:
    usuario = usuario or current_user
    if not usuario or not usuario.is_authenticated or usuario.rol is None:
        return False
    return usuario.rol.nombre in PERMISOS.get(funcion, set())


def requiere(funcion: str):
    """Decorador: exige sesión y que el perfil tenga habilitada la función (RNF-09)."""
    def deco(vista):
        @wraps(vista)
        @login_required
        def envoltura(*args, **kwargs):
            if not puede(funcion):
                abort(403)
            return vista(*args, **kwargs)
        return envoltura
    return deco
