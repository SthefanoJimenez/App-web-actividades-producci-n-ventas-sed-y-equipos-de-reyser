"""Vista de campo del técnico: PT-02 a PT-09 (CU-06 a CU-13)."""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (EST_BORRADOR, EST_ENVIADO, EST_OBSERVADO, Actividad, ActividadMaterial,
                      ActividadPersonal, DocumentoSeguridad, Evidencia, HistorialEstado, Material,
                      Medicion, OrdenMantenimiento, TipoDocumentoSeguridad, TipoEvidencia, TipoMedicion)
from ..permisos import requiere
from ..services import archivos
from ..services.registro import PASOS, TransicionInvalida, cambiar_estado, evaluar_completitud
from ..services.util import a_decimal, a_fecha_hora, a_int

bp = Blueprint("campo", __name__, url_prefix="/campo")


# ---------------------------------------------------------------------------
# Utilidades de acceso (RN-12, RN-07)
# ---------------------------------------------------------------------------
def _ordenes_cuadrilla():
    if not current_user.id_cuadrilla:
        return OrdenMantenimiento.query.filter(db.false())
    return OrdenMantenimiento.query.filter(OrdenMantenimiento.id_cuadrilla == current_user.id_cuadrilla,
                                           OrdenMantenimiento.estado != "ANULADA")


def _actividad(id_actividad, editable=False):
    act = db.get_or_404(Actividad, id_actividad)
    if not current_user.id_cuadrilla or act.orden.id_cuadrilla != current_user.id_cuadrilla:
        abort(403)
    if editable and not act.editable:
        flash("El registro ya fue enviado y no puede modificarse (RN-07).", "warning")
        return None
    return act


def _contexto_paso(act, paso):
    return {"act": act, "paso_actual": paso, "pasos": PASOS, "comp": evaluar_completitud(act)}


def _siguiente(act, paso):
    if request.form.get("accion") == "continuar" and paso < 5:
        return redirect(url_for(PASOS[paso][3], id_actividad=act.id_actividad))
    return redirect(url_for(PASOS[paso - 1][3], id_actividad=act.id_actividad))


# ---------------------------------------------------------------------------
# Menú y bandeja
# ---------------------------------------------------------------------------
@bp.route("/")
@requiere("registro")
def menu():
    ordenes = _ordenes_cuadrilla().all()
    asignadas = [o for o in ordenes if o.estado == "ASIGNADA"]
    acts = [o.actividad_vigente for o in ordenes if o.actividad_vigente]
    en_registro = [a for a in acts if a.estado == EST_BORRADOR]
    observadas = [a for a in acts if a.estado == EST_OBSERVADO]
    return render_template("campo/menu.html", n_asignadas=len(asignadas), n_registro=len(en_registro),
                           n_observadas=len(observadas))


@bp.route("/bandeja")
@requiere("registro")
def bandeja():
    tab = request.args.get("tab", "asignadas")
    ordenes = _ordenes_cuadrilla().order_by(OrdenMantenimiento.fecha_programada).all()
    grupos = {"asignadas": [], "registro": [], "observadas": [], "enviadas": []}
    for o in ordenes:
        a = o.actividad_vigente
        if o.estado == "ASIGNADA" and not a:
            grupos["asignadas"].append((o, None))
        elif a and a.estado == EST_BORRADOR:
            grupos["registro"].append((o, a))
        elif a and a.estado == EST_OBSERVADO:
            grupos["observadas"].append((o, a))
        elif a:
            grupos["enviadas"].append((o, a))
    grupos["enviadas"].sort(key=lambda t: t[1].fecha_envio or datetime.min, reverse=True)
    if tab not in grupos:
        tab = "asignadas"
    comp = {a.id_actividad: evaluar_completitud(a) for g in ("registro", "observadas") for _, a in grupos[g]}
    return render_template("campo/bandeja.html", tab=tab, grupos=grupos, comp=comp)


@bp.route("/orden/<int:id_om>")
@requiere("registro")
def orden(id_om):
    om = db.get_or_404(OrdenMantenimiento, id_om)
    if om.id_cuadrilla != current_user.id_cuadrilla:
        abort(403)
    if om.actividad_vigente:
        return redirect(url_for("campo.detalle", id_actividad=om.actividad_vigente.id_actividad))
    return render_template("campo/orden.html", om=om, pasos=PASOS)


@bp.route("/orden/<int:id_om>/iniciar", methods=["POST"])
@requiere("registro")
def iniciar(id_om):
    om = db.get_or_404(OrdenMantenimiento, id_om)
    if om.id_cuadrilla != current_user.id_cuadrilla:
        abort(403)
    if om.actividad_vigente:
        return redirect(url_for("campo.detalle", id_actividad=om.actividad_vigente.id_actividad))
    if om.estado != "ASIGNADA":
        flash("La orden no está disponible para registro.", "warning")
        return redirect(url_for("campo.bandeja"))
    act = Actividad(orden=om, id_subestacion=om.id_subestacion, id_usuario_registra=current_user.id_usuario,
                    estado=EST_BORRADOR, fecha_inicio=datetime.now().replace(second=0, microsecond=0))
    om.estado = "EN_EJECUCION"
    db.session.add(act)
    db.session.flush()
    db.session.add(HistorialEstado(actividad=act, estado_anterior=None, estado_nuevo=EST_BORRADOR,
                                   id_usuario=current_user.id_usuario, comentario="Inicio del registro en campo"))
    db.session.commit()
    flash("Registro iniciado. Comience por la documentación de seguridad.", "success")
    return redirect(url_for("campo.paso_seguridad", id_actividad=act.id_actividad))


@bp.route("/actividad/<int:id_actividad>")
@requiere("registro")
def detalle(id_actividad):
    act = _actividad(id_actividad)
    return render_template("campo/detalle.html", **_contexto_paso(act, 0))


# ---------------------------------------------------------------------------
# Paso 1: documentación de seguridad (CU-08, RN-02, RN-03)
# ---------------------------------------------------------------------------
@bp.route("/actividad/<int:id_actividad>/seguridad", methods=["GET", "POST"])
@requiere("registro")
def paso_seguridad(id_actividad):
    act = _actividad(id_actividad)
    tipos = TipoDocumentoSeguridad.query.filter_by(estado=True).order_by(TipoDocumentoSeguridad.orden).all()
    integrantes = act.orden.cuadrilla.integrantes_activos if act.orden.cuadrilla else []

    if request.method == "POST":
        if not act.editable:
            flash("El registro ya fue enviado y no puede modificarse (RN-07).", "warning")
            return redirect(url_for("campo.detalle", id_actividad=act.id_actividad))
        # Participantes de la charla = personal de la actividad (RN-03)
        ids = {a_int(x) for x in request.form.getlist("participantes")}
        validos = {u.id_usuario for u in integrantes}
        act.personal = [ActividadPersonal(id_usuario=uid, funcion=(request.form.get(f"funcion_{uid}") or "")[:60])
                        for uid in ids if uid in validos]
        errores = []
        docs = {d.id_tipo_doc: d for d in act.documentos}
        for t in tipos:
            codigo = (request.form.get(f"codigo_{t.id_tipo_doc}") or "").strip()[:40]
            fh = a_fecha_hora(request.form.get(f"fecha_{t.id_tipo_doc}"))
            archivo = request.files.get(f"archivo_{t.id_tipo_doc}")
            doc = docs.get(t.id_tipo_doc)
            if not (codigo or fh or (archivo and archivo.filename)) and not doc:
                continue
            if not doc:
                if not codigo or not fh:
                    errores.append(f"{t.nombre}: indique el código del formato y la fecha y hora.")
                    continue
                doc = DocumentoSeguridad(actividad=act, id_tipo_doc=t.id_tipo_doc,
                                         id_usuario_registra=current_user.id_usuario,
                                         codigo_formato=codigo, fecha_hora=fh)
                db.session.add(doc)
            else:
                doc.codigo_formato = codigo or doc.codigo_formato
                doc.fecha_hora = fh or doc.fecha_hora
            if archivo and archivo.filename:
                try:
                    rel, nombre = archivos.guardar_documento(archivo, f"documentos/{act.id_actividad}")
                    archivos.eliminar(doc.ruta_archivo)
                    doc.ruta_archivo, doc.nombre_archivo = rel, nombre
                except archivos.ArchivoInvalido as exc:
                    errores.append(f"{t.nombre}: {exc}")
        db.session.commit()
        for e in errores:
            flash(e, "danger")
        if not errores:
            flash("Documentación de seguridad guardada.", "success")
            return _siguiente(act, 1)
        return redirect(url_for("campo.paso_seguridad", id_actividad=act.id_actividad))

    docs = {d.id_tipo_doc: d for d in act.documentos}
    seleccionados = {p.id_usuario: p.funcion for p in act.personal}
    return render_template("campo/paso_seguridad.html", tipos=tipos, docs=docs, integrantes=integrantes,
                           seleccionados=seleccionados, **_contexto_paso(act, 1))


# ---------------------------------------------------------------------------
# Paso 2: datos técnicos y mediciones (CU-07, RN-04)
# ---------------------------------------------------------------------------
@bp.route("/actividad/<int:id_actividad>/datos", methods=["GET", "POST"])
@requiere("registro")
def paso_datos(id_actividad):
    act = _actividad(id_actividad)
    tipos = TipoMedicion.query.filter_by(estado=True).order_by(TipoMedicion.orden).all()
    if request.method == "POST":
        if not act.editable:
            flash("El registro ya fue enviado y no puede modificarse (RN-07).", "warning")
            return redirect(url_for("campo.detalle", id_actividad=act.id_actividad))
        ini = a_fecha_hora(request.form.get("fecha_inicio"))
        fin = a_fecha_hora(request.form.get("fecha_fin"))
        if ini and fin and fin < ini:
            flash("La hora de término no puede ser anterior a la hora de inicio (RV-04).", "danger")
            fin = None
        act.fecha_inicio, act.fecha_fin = ini, fin
        act.descripcion = (request.form.get("descripcion") or "").strip()[:400] or None
        act.observacion_tecnica = (request.form.get("observacion_tecnica") or "").strip()[:400] or None
        lat, lon = a_decimal(request.form.get("latitud")), a_decimal(request.form.get("longitud"))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            act.latitud, act.longitud = lat.quantize(a_decimal("0.000001")), lon.quantize(a_decimal("0.000001"))
            act.precision_m = a_decimal(request.form.get("precision"))
        actuales = {m.id_tipo_medicion: m for m in act.mediciones}
        for t in tipos:
            valor = a_decimal(request.form.get(f"medicion_{t.id_tipo_medicion}"))
            m = actuales.get(t.id_tipo_medicion)
            if valor is None:
                if m:
                    act.mediciones.remove(m)
            elif m:
                m.valor = valor
            else:
                act.mediciones.append(Medicion(id_tipo_medicion=t.id_tipo_medicion, valor=valor))
        db.session.commit()
        flash("Datos técnicos guardados.", "success")
        return _siguiente(act, 2)
    valores = {m.id_tipo_medicion: m for m in act.mediciones}
    return render_template("campo/paso_datos.html", tipos=tipos, valores=valores, **_contexto_paso(act, 2))


# ---------------------------------------------------------------------------
# Paso 3: materiales (CU-11, RN-05)
# ---------------------------------------------------------------------------
@bp.route("/actividad/<int:id_actividad>/materiales")
@requiere("registro")
def paso_materiales(id_actividad):
    act = _actividad(id_actividad)
    tab = request.args.get("tab", "instalados")
    return render_template("campo/paso_materiales.html", tab=tab, **_contexto_paso(act, 3))


@bp.route("/actividad/<int:id_actividad>/materiales/agregar", methods=["POST"])
@requiere("registro")
def material_agregar(id_actividad):
    act = _actividad(id_actividad, editable=True)
    if act is None:
        return redirect(url_for("campo.detalle", id_actividad=id_actividad))
    retirado = request.form.get("es_retirado") == "1"
    mat = db.session.get(Material, a_int(request.form.get("id_material"), 0))
    cantidad = a_decimal(request.form.get("cantidad"), a_decimal("1"))
    if not mat or not mat.estado:
        flash("Seleccione un material del catálogo vigente (RN-05).", "danger")
    elif cantidad is None or cantidad <= 0:
        flash("La cantidad debe ser mayor que cero (RV-05).", "danger")
    else:
        existente = next((m for m in act.materiales if m.id_material == mat.id_material
                          and m.es_retirado == retirado), None)
        if existente:
            existente.cantidad += cantidad
        else:
            act.materiales.append(ActividadMaterial(id_material=mat.id_material, cantidad=cantidad,
                                                    es_retirado=retirado))
        db.session.commit()
        flash(f"{mat.denominacion} agregado.", "success")
    return redirect(url_for("campo.paso_materiales", id_actividad=act.id_actividad,
                            tab="retirados" if retirado else "instalados"))


@bp.route("/actividad/<int:id_actividad>/materiales/<int:id_am>", methods=["POST"])
@requiere("registro")
def material_editar(id_actividad, id_am):
    act = _actividad(id_actividad, editable=True)
    if act is None:
        return redirect(url_for("campo.detalle", id_actividad=id_actividad))
    am = next((m for m in act.materiales if m.id_actividad_material == id_am), None)
    if not am:
        abort(404)
    tab = "retirados" if am.es_retirado else "instalados"
    if request.form.get("accion") == "eliminar":
        act.materiales.remove(am)
        flash("Material quitado del registro.", "info")
    else:
        cantidad = a_decimal(request.form.get("cantidad"))
        if cantidad is None or cantidad <= 0:
            flash("La cantidad debe ser mayor que cero (RV-05).", "danger")
            return redirect(url_for("campo.paso_materiales", id_actividad=act.id_actividad, tab=tab))
        am.cantidad = cantidad
    db.session.commit()
    return redirect(url_for("campo.paso_materiales", id_actividad=act.id_actividad, tab=tab))


# ---------------------------------------------------------------------------
# Paso 4: evidencias fotográficas (CU-10, RN-01, RN-06)
# ---------------------------------------------------------------------------
@bp.route("/actividad/<int:id_actividad>/evidencias", methods=["GET", "POST"])
@requiere("registro")
def paso_evidencias(id_actividad):
    act = _actividad(id_actividad)
    tipos = TipoEvidencia.query.filter_by(estado=True).order_by(TipoEvidencia.orden).all()
    if request.method == "POST":
        if not act.editable:
            flash("El registro ya fue enviado y no puede modificarse (RN-07).", "warning")
            return redirect(url_for("campo.detalle", id_actividad=act.id_actividad))
        tipo = db.session.get(TipoEvidencia, a_int(request.form.get("id_tipo_evidencia"), 0))
        fotos = [f for f in request.files.getlist("fotos") if f and f.filename]
        if not tipo:
            flash("Indique el momento del trabajo de la fotografía (RV-07).", "danger")
        elif not fotos:
            flash("Seleccione o capture al menos una fotografía.", "danger")
        else:
            lat, lon = a_decimal(request.form.get("latitud")), a_decimal(request.form.get("longitud"))
            cargadas = 0
            for f in fotos:
                try:
                    rel, nombre, digest, tam, fexif = archivos.guardar_foto(f, f"evidencias/{act.id_actividad}")
                except archivos.ArchivoInvalido as exc:
                    flash(f"{f.filename}: {exc}", "danger")
                    continue
                if Evidencia.query.filter_by(hash_archivo=digest).first():
                    archivos.eliminar(rel)
                    flash(f"{f.filename}: esta fotografía ya fue cargada antes y no puede reutilizarse.", "danger")
                    continue
                db.session.add(Evidencia(
                    actividad=act, id_tipo_evidencia=tipo.id_tipo_evidencia,
                    id_usuario_captura=current_user.id_usuario, nombre_archivo=nombre[:150], ruta_archivo=rel,
                    hash_archivo=digest, tamano_bytes=tam, fecha_captura=fexif or datetime.now(),
                    latitud=lat.quantize(a_decimal("0.000001")) if lat is not None else None,
                    longitud=lon.quantize(a_decimal("0.000001")) if lon is not None else None,
                    equipo_identificado=act.subestacion.codigo))
                try:
                    db.session.commit()
                    cargadas += 1
                except IntegrityError:
                    db.session.rollback()
                    archivos.eliminar(rel)
                    flash(f"{f.filename}: fotografía duplicada.", "danger")
            if cargadas:
                flash(f"{cargadas} fotografía(s) cargada(s) como «{tipo.nombre}».", "success")
        return redirect(url_for("campo.paso_evidencias", id_actividad=act.id_actividad))
    por_tipo = {t.id_tipo_evidencia: [e for e in act.evidencias if e.id_tipo_evidencia == t.id_tipo_evidencia]
                for t in tipos}
    return render_template("campo/paso_evidencias.html", tipos=tipos, por_tipo=por_tipo, **_contexto_paso(act, 4))


@bp.route("/actividad/<int:id_actividad>/evidencias/<int:id_evidencia>/eliminar", methods=["POST"])
@requiere("registro")
def evidencia_eliminar(id_actividad, id_evidencia):
    act = _actividad(id_actividad, editable=True)
    if act is None:
        return redirect(url_for("campo.detalle", id_actividad=id_actividad))
    ev = Evidencia.query.filter_by(id_evidencia=id_evidencia, id_actividad=act.id_actividad).first_or_404()
    ruta = ev.ruta_archivo
    db.session.delete(ev)
    db.session.commit()
    archivos.eliminar(ruta)
    flash("Fotografía retirada del borrador.", "info")
    return redirect(url_for("campo.paso_evidencias", id_actividad=act.id_actividad))


# ---------------------------------------------------------------------------
# Paso 5: validación y envío (CU-12, CU-13)
# ---------------------------------------------------------------------------
@bp.route("/actividad/<int:id_actividad>/validacion")
@requiere("registro")
def paso_validacion(id_actividad):
    act = _actividad(id_actividad)
    return render_template("campo/paso_validacion.html", **_contexto_paso(act, 5))


@bp.route("/actividad/<int:id_actividad>/enviar", methods=["POST"])
@requiere("registro")
def enviar(id_actividad):
    act = _actividad(id_actividad)
    comp = evaluar_completitud(act)  # se vuelve a evaluar en el servidor (DA-06)
    if not comp.completo:
        flash("El registro tiene requisitos pendientes y no puede enviarse.", "danger")
        return redirect(url_for("campo.paso_validacion", id_actividad=act.id_actividad))
    era_observado = act.estado == EST_OBSERVADO
    try:
        cambiar_estado(act, EST_ENVIADO, current_user,
                       "Reenvío tras subsanar observación" if era_observado else "Envío desde campo")
    except TransicionInvalida as exc:
        flash(str(exc), "danger")
        return redirect(url_for("campo.paso_validacion", id_actividad=act.id_actividad))
    if era_observado:
        for o in act.observaciones:
            if o.estado == "PENDIENTE":
                o.estado, o.fecha_subsanacion = "SUBSANADA", datetime.now()
    db.session.commit()
    flash("Registro enviado. Pasa a revisión del jefe de área.", "success")
    return redirect(url_for("campo.bandeja", tab="enviadas"))


# ---------------------------------------------------------------------------
# Consultar evidencias propias de la cuadrilla
# ---------------------------------------------------------------------------
@bp.route("/evidencias")
@requiere("registro")
def evidencias():
    acts = [o.actividad_vigente for o in _ordenes_cuadrilla().order_by(OrdenMantenimiento.fecha_programada.desc())
            if o.actividad_vigente and o.actividad_vigente.evidencias]
    return render_template("campo/evidencias.html", acts=acts, EST_ENVIADO=EST_ENVIADO)
