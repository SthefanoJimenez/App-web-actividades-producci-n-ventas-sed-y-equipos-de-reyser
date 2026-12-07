"""Servicios JSON (subconjunto del catálogo de la Tabla 19) que usan las
pantallas y que pueden consumir otros clientes con la sesión iniciada."""
from flask import Blueprint, abort, jsonify, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import ROL_TECNICO, Actividad, Evidencia, Material
from ..permisos import puede
from ..services.registro import evaluar_completitud

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.route("/materiales")
@login_required
def materiales():
    """Buscador del catálogo homologado (RN-05). Solo materiales vigentes."""
    texto = (request.args.get("q") or "").strip()
    q = Material.query.filter(Material.estado.is_(True))
    if texto:
        like = f"%{texto}%"
        q = q.filter(db.or_(Material.codigo.ilike(like), Material.denominacion.ilike(like),
                            Material.denominacion_alterna.ilike(like)))
    return jsonify([{
        "id": m.id_material, "codigo": m.codigo, "denominacion": m.denominacion,
        "unidad": m.unidad.codigo, "especificacion": m.especificacion or "",
    } for m in q.order_by(Material.denominacion).limit(15)])


def _actividad(id_actividad):
    act = db.get_or_404(Actividad, id_actividad)
    if current_user.tiene_rol(ROL_TECNICO):
        if act.orden.id_cuadrilla != current_user.id_cuadrilla:
            abort(403)
    elif not puede("consulta"):
        abort(403)
    return act


@bp.route("/actividades/<int:id_actividad>/completitud")
@login_required
def completitud(id_actividad):
    """CU-12: misma verificación para el técnico y para la oficina."""
    return jsonify(evaluar_completitud(_actividad(id_actividad)).as_dict())


@bp.route("/actividades/<int:id_actividad>/evidencias")
@login_required
def evidencias(id_actividad):
    act = _actividad(id_actividad)
    return jsonify([{
        "id": e.id_evidencia, "tipo": e.tipo.nombre, "fecha_captura": e.fecha_captura.isoformat(),
        "latitud": float(e.latitud) if e.latitud is not None else None,
        "longitud": float(e.longitud) if e.longitud is not None else None,
        "hash": e.hash_archivo,
    } for e in Evidencia.query.filter_by(id_actividad=act.id_actividad).order_by(Evidencia.id_evidencia)])
