"""PT-10 Bandeja de registros pendientes y PT-11 Revisión (CU-14, CU-15)."""
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (EST_APROBADO, EST_ENVIADO, EST_OBSERVADO, Actividad, Cuadrilla, HistorialEstado,
                      Observacion, OrdenMantenimiento, TipoObservacion, TipoTrabajo)
from ..permisos import requiere
from ..services.registro import TransicionInvalida, cambiar_estado, evaluar_completitud
from ..services.util import a_int

bp = Blueprint("revision", __name__, url_prefix="/revision")


@bp.route("/")
@requiere("revision")
def bandeja():
    id_cuadrilla = a_int(request.args.get("cuadrilla"))
    id_tipo = a_int(request.args.get("tipo"))
    estado = request.args.get("estado") or EST_ENVIADO
    q = Actividad.query.join(OrdenMantenimiento)
    if estado in (EST_ENVIADO, EST_OBSERVADO):
        q = q.filter(Actividad.estado == estado)
    else:
        estado = "TODOS"
        q = q.filter(Actividad.estado.in_([EST_ENVIADO, EST_OBSERVADO]))
    if id_cuadrilla:
        q = q.filter(OrdenMantenimiento.id_cuadrilla == id_cuadrilla)
    if id_tipo:
        q = q.filter(OrdenMantenimiento.id_tipo_trabajo == id_tipo)
    acts = q.order_by(Actividad.fecha_envio.asc().nullslast()).all()

    ahora = datetime.now()
    enviados = Actividad.query.filter_by(estado=EST_ENVIADO).all()
    espera = [(ahora - a.fecha_envio).total_seconds() / 3600 for a in enviados if a.fecha_envio]
    inicio_dia = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    kpi = {
        "en_cola": len(enviados),
        "espera_prom": round(sum(espera) / len(espera), 1) if espera else None,
        # Enviados que siguen cumpliendo todas las reglas de contenido (RV-08 no aplica ya enviados)
        "listos": sum(1 for a in enviados
                      if all(r.ok for r in evaluar_completitud(a).reglas if r.codigo != "RV-08")),
        "observados": Actividad.query.filter_by(estado=EST_OBSERVADO).count(),
        "validados_hoy": db.session.query(func.count(HistorialEstado.id_historial)).filter(
            HistorialEstado.estado_nuevo == EST_APROBADO, HistorialEstado.fecha >= inicio_dia).scalar(),
    }
    return render_template("revision/bandeja.html", acts=acts, kpi=kpi, estado=estado,
                           cuadrillas=Cuadrilla.query.order_by(Cuadrilla.codigo).all(),
                           tipos=TipoTrabajo.query.order_by(TipoTrabajo.nombre).all(),
                           f_cuadrilla=id_cuadrilla, f_tipo=id_tipo, ahora=ahora)


@bp.route("/<int:id_actividad>")
@requiere("revision")
def revisar(id_actividad):
    act = db.get_or_404(Actividad, id_actividad)
    tipos_obs = TipoObservacion.query.filter_by(estado=True).order_by(TipoObservacion.nombre).all()
    return render_template("revision/revisar.html", act=act, comp=evaluar_completitud(act), tipos_obs=tipos_obs)


@bp.route("/<int:id_actividad>/decidir", methods=["POST"])
@requiere("revision")
def decidir(id_actividad):
    act = db.get_or_404(Actividad, id_actividad)
    decision = request.form.get("decision")
    try:
        if decision == "aprobar":
            cambiar_estado(act, EST_APROBADO, current_user, (request.form.get("comentario") or "")[:400] or None)
            act.orden.estado = "EJECUTADA"
            db.session.commit()
            flash(f"Registro {act.orden.numero} aprobado. Queda disponible para valorización.", "success")
        elif decision == "observar":
            tipo = db.session.get(TipoObservacion, a_int(request.form.get("id_tipo_observacion"), 0))
            detalle = (request.form.get("detalle") or "").strip()
            if not tipo or not detalle:
                flash("Para observar indique el motivo y el detalle (RN-08).", "danger")
                return redirect(url_for("revision.revisar", id_actividad=act.id_actividad))
            cambiar_estado(act, EST_OBSERVADO, current_user, f"{tipo.nombre}: {detalle}"[:400])
            db.session.add(Observacion(actividad=act, id_tipo_observacion=tipo.id_tipo_observacion,
                                       id_usuario_atiende=current_user.id_usuario, ambito="INTERNA",
                                       descripcion=detalle[:400]))
            db.session.commit()
            flash(f"Registro {act.orden.numero} observado y devuelto a la cuadrilla.", "warning")
        else:
            flash("Decisión no válida.", "danger")
    except TransicionInvalida as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("revision.bandeja"))
