"""PT-12 Consulta de actividades y ficha de la actividad."""
import csv
import io
import os
import zipfile

from flask import Blueprint, Response, abort, render_template, request, send_file
from flask_login import current_user

from ..audit import registrar_bitacora
from ..extensions import db
from ..models import (ESTADO_ACTIVIDAD_ETIQUETA, ESTADOS_ACTIVIDAD, ROL_TECNICO, Actividad, Cuadrilla,
                      OrdenMantenimiento, Sector, Subestacion, TipoTrabajo, Usuario)
from ..permisos import requiere
from ..services.archivos import ArchivoInvalido, ruta_absoluta
from ..services.registro import evaluar_completitud
from ..services.util import a_fecha, a_int

bp = Blueprint("consulta", __name__, url_prefix="/consulta")


def _filtrar():
    f = {
        "desde": a_fecha(request.args.get("desde")), "hasta": a_fecha(request.args.get("hasta")),
        "subestacion": a_int(request.args.get("subestacion")), "sector": a_int(request.args.get("sector")),
        "tipo": a_int(request.args.get("tipo")), "cuadrilla": a_int(request.args.get("cuadrilla")),
        "tecnico": a_int(request.args.get("tecnico")), "estado": request.args.get("estado") or "",
        "texto": (request.args.get("texto") or "").strip(),
    }
    q = Actividad.query.join(OrdenMantenimiento).join(Subestacion, Actividad.id_subestacion ==
                                                      Subestacion.id_subestacion)
    if current_user.tiene_rol(ROL_TECNICO):  # RN-12
        q = q.filter(OrdenMantenimiento.id_cuadrilla == (current_user.id_cuadrilla or -1))
    if f["desde"]:
        q = q.filter(OrdenMantenimiento.fecha_programada >= f["desde"])
    if f["hasta"]:
        q = q.filter(OrdenMantenimiento.fecha_programada <= f["hasta"])
    if f["subestacion"]:
        q = q.filter(Actividad.id_subestacion == f["subestacion"])
    if f["sector"]:
        q = q.filter(Subestacion.id_sector == f["sector"])
    if f["tipo"]:
        q = q.filter(OrdenMantenimiento.id_tipo_trabajo == f["tipo"])
    if f["cuadrilla"]:
        q = q.filter(OrdenMantenimiento.id_cuadrilla == f["cuadrilla"])
    if f["tecnico"]:
        q = q.filter(Actividad.id_usuario_registra == f["tecnico"])
    if f["estado"] in ESTADOS_ACTIVIDAD:
        q = q.filter(Actividad.estado == f["estado"])
    if f["texto"]:
        like = f"%{f['texto']}%"
        q = q.filter(db.or_(OrdenMantenimiento.numero.ilike(like), Subestacion.codigo.ilike(like),
                            Actividad.descripcion.ilike(like)))
    return q.order_by(OrdenMantenimiento.fecha_programada.desc(), Actividad.id_actividad.desc()), f


@bp.route("/")
@requiere("consulta")
def actividades():
    q, f = _filtrar()
    pagina = a_int(request.args.get("page"), 1)
    pag = q.paginate(page=pagina, per_page=20, error_out=False)
    return render_template(
        "consulta/actividades.html", pag=pag, f=f, estados=ESTADO_ACTIVIDAD_ETIQUETA,
        subestaciones=Subestacion.query.order_by(Subestacion.codigo).all(),
        sectores=Sector.query.order_by(Sector.nombre).all(),
        tipos=TipoTrabajo.query.order_by(TipoTrabajo.nombre).all(),
        cuadrillas=Cuadrilla.query.order_by(Cuadrilla.codigo).all(),
        tecnicos=Usuario.query.filter(Usuario.id_cuadrilla.isnot(None)).order_by(Usuario.apellidos).all())


@bp.route("/exportar.csv")
@requiere("consulta")
def exportar_csv():
    q, _ = _filtrar()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Actividad", "Orden", "Ticket", "Fecha programada", "Subestación", "Denominación", "Sector",
                "Alimentador", "Tipo de trabajo", "Cuadrilla", "Técnico", "Inicio", "Término", "Estado",
                "Evidencias", "Materiales", "Importe"])
    for a in q.all():
        o = a.orden
        w.writerow([a.codigo, o.numero, o.ticket_origen or "", o.fecha_programada.isoformat(), a.subestacion.codigo,
                    a.subestacion.denominacion, a.subestacion.sector.nombre, a.subestacion.alimentador or "",
                    o.tipo_trabajo.nombre, o.cuadrilla.codigo if o.cuadrilla else "", a.registrador.nombre_completo,
                    a.fecha_inicio.isoformat(" ", "minutes") if a.fecha_inicio else "",
                    a.fecha_fin.isoformat(" ", "minutes") if a.fecha_fin else "",
                    ESTADO_ACTIVIDAD_ETIQUETA[a.estado][0], len(a.evidencias), len(a.materiales),
                    f"{a.importe_total:.2f}"])
    registrar_bitacora("EXPORT", "actividad", detalle={"formato": "csv", "filtros": dict(request.args)})
    db.session.commit()
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=actividades.csv"})


def _cargar(id_actividad):
    act = db.get_or_404(Actividad, id_actividad)
    if current_user.tiene_rol(ROL_TECNICO) and act.orden.id_cuadrilla != current_user.id_cuadrilla:
        abort(403)
    return act


@bp.route("/actividad/<int:id_actividad>")
@requiere("consulta")
def ficha(id_actividad):
    act = _cargar(id_actividad)
    return render_template("consulta/ficha.html", act=act, comp=evaluar_completitud(act))


@bp.route("/actividad/<int:id_actividad>/evidencias.zip")
@requiere("consulta")
def evidencias_zip(id_actividad):
    """Descarga del lote completo de evidencias de la actividad (Figura 16)."""
    act = _cargar(id_actividad)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        indice = ["archivo;tipo;fecha_captura;latitud;longitud;sha256"]
        for i, ev in enumerate(act.evidencias, 1):
            nombre = f"{i:02d}_{(ev.tipo.codigo or 'EV')}_{os.path.basename(ev.ruta_archivo)}"
            try:
                z.write(ruta_absoluta(ev.ruta_archivo), nombre)
            except (FileNotFoundError, ArchivoInvalido):
                nombre += " (NO ENCONTRADO)"
            indice.append(f"{nombre};{ev.tipo.nombre};{ev.fecha_captura:%Y-%m-%d %H:%M};"
                          f"{ev.latitud or ''};{ev.longitud or ''};{ev.hash_archivo}")
        z.writestr("indice_evidencias.csv", "﻿" + "\n".join(indice))
    buf.seek(0)
    registrar_bitacora("EXPORT", "evidencia", act.id_actividad, {"formato": "zip"})
    db.session.commit()
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name=f"evidencias_{act.orden.numero}.zip")
