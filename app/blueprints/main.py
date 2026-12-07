"""PT-02 Menú principal según el perfil."""
from flask import Blueprint, redirect, render_template, send_file, url_for, abort
from flask_login import current_user, login_required
from sqlalchemy import func

from ..extensions import db
from ..models import (EST_APROBADO, EST_BORRADOR, EST_CONSOLIDADO, EST_ENVIADO, EST_OBSERVADO,
                      ROL_TECNICO, Actividad, DocumentoSeguridad, Evidencia, Expediente,
                      OrdenMantenimiento)
from ..permisos import puede
from ..services.archivos import ArchivoInvalido, ruta_absoluta
from ..services.util import periodo_actual, rango_periodo

bp = Blueprint("main", __name__)


@bp.route("/")
@login_required
def inicio():
    if current_user.tiene_rol(ROL_TECNICO):
        return redirect(url_for("campo.menu"))
    return redirect(url_for("main.resumen"))


@bp.route("/resumen")
@login_required
def resumen():
    if current_user.tiene_rol(ROL_TECNICO):
        return redirect(url_for("campo.menu"))
    periodo = periodo_actual()
    ini, fin = rango_periodo(periodo)
    en_periodo = Actividad.fecha_inicio.between(ini, fin)
    conteo = dict(db.session.query(Actividad.estado, func.count()).filter(en_periodo)
                  .group_by(Actividad.estado).all())
    kpi = {
        "ejecutadas": sum(conteo.get(e, 0) for e in (EST_ENVIADO, EST_OBSERVADO, EST_APROBADO, EST_CONSOLIDADO)),
        "pendientes": Actividad.query.filter_by(estado=EST_ENVIADO).count(),
        "observadas": Actividad.query.filter_by(estado=EST_OBSERVADO).count(),
        "remitidos": Expediente.query.filter(Expediente.estado.in_(["REMITIDO", "OBSERVADO", "CONFORME"])).count(),
        "en_registro": conteo.get(EST_BORRADOR, 0),
        "sin_cuadrilla": OrdenMantenimiento.query.filter_by(estado="PROGRAMADA").count(),
    }
    recientes = (Actividad.query.filter(Actividad.estado.in_([EST_ENVIADO, EST_OBSERVADO, EST_BORRADOR]))
                 .order_by(Actividad.fecha_envio.desc().nullslast(), Actividad.id_actividad.desc()).limit(8).all())
    expedientes = Expediente.query.order_by(Expediente.fecha_generacion.desc()).limit(3).all()
    return render_template("resumen.html", kpi=kpi, recientes=recientes, expedientes=expedientes,
                           periodo=periodo)


@bp.route("/archivo/evidencia/<int:id_evidencia>")
@login_required
def archivo_evidencia(id_evidencia):
    ev = db.get_or_404(Evidencia, id_evidencia)
    _verificar_acceso(ev.actividad)
    try:
        return send_file(ruta_absoluta(ev.ruta_archivo), mimetype="image/jpeg", max_age=3600)
    except (FileNotFoundError, ArchivoInvalido):
        abort(404)


@bp.route("/archivo/documento/<int:id_documento>")
@login_required
def archivo_documento(id_documento):
    doc = db.get_or_404(DocumentoSeguridad, id_documento)
    _verificar_acceso(doc.actividad)
    if not doc.ruta_archivo:
        abort(404)
    try:
        return send_file(ruta_absoluta(doc.ruta_archivo), download_name=doc.nombre_archivo or "documento")
    except (FileNotFoundError, ArchivoInvalido):
        abort(404)


def _verificar_acceso(act):
    """RN-12: el técnico solo accede a lo de su cuadrilla."""
    if current_user.tiene_rol(ROL_TECNICO):
        if not current_user.id_cuadrilla or act.orden.id_cuadrilla != current_user.id_cuadrilla:
            abort(403)
    elif not puede("consulta"):
        abort(403)
