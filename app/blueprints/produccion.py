"""PT-13 Valorización, PT-14 Consolidación y PT-15 Exportación (CU-16 a CU-18)."""
import csv
import io
import zipfile
from datetime import datetime
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..audit import registrar_bitacora
from ..extensions import db
from ..models import (EST_APROBADO, EST_CONSOLIDADO, ESTADO_ACTIVIDAD_ETIQUETA, Actividad,
                      ActividadPartida, Expediente, Observacion, OrdenMantenimiento, Partida,
                      TipoObservacion)
from ..permisos import requiere
from ..services.registro import TransicionInvalida, cambiar_estado
from ..services.util import a_decimal, a_int, periodo_actual, rango_periodo, validar_periodo

bp = Blueprint("produccion", __name__, url_prefix="/produccion")


def _acts_periodo(periodo, estados=None):
    ini, fin = rango_periodo(periodo)
    q = Actividad.query.join(OrdenMantenimiento).filter(
        db.func.coalesce(Actividad.fecha_fin, Actividad.fecha_inicio) >= ini,
        db.func.coalesce(Actividad.fecha_fin, Actividad.fecha_inicio) < fin)
    if estados:
        q = q.filter(Actividad.estado.in_(estados))
    return q.order_by(OrdenMantenimiento.numero).all()


def _partidas_vigentes(fecha):
    fecha = (fecha or datetime.now()).date()
    return (Partida.query.filter(Partida.estado.is_(True), Partida.fecha_vigencia_inicio <= fecha,
                                 db.or_(Partida.fecha_vigencia_fin.is_(None), Partida.fecha_vigencia_fin >= fecha))
            .order_by(Partida.codigo).all())


def _expediente_bloqueante(periodo):
    """RN-11: un periodo consolidado y presentado al cliente no admite nuevas actividades."""
    return Expediente.query.filter(Expediente.periodo == periodo,
                                   Expediente.estado.in_(["REMITIDO", "OBSERVADO", "CONFORME"])).first()


# ---------------------------------------------------------------------------
# Valorización
# ---------------------------------------------------------------------------
@bp.route("/valorizacion")
@requiere("valorizacion")
def valorizacion():
    periodo = validar_periodo(request.args.get("periodo") or periodo_actual())
    filtro = request.args.get("filtro", "todas")
    acts = _acts_periodo(periodo, [EST_APROBADO, EST_CONSOLIDADO])
    valorizadas = [a for a in acts if a.partidas]
    if filtro == "valorizadas":
        lista = valorizadas
    elif filtro == "pendientes":
        lista = [a for a in acts if not a.partidas]
    else:
        lista = acts
    total = sum((a.importe_total for a in acts), Decimal("0"))
    partidas = {a.id_actividad: _partidas_vigentes(a.fecha_fin or a.fecha_inicio) for a in lista}
    return render_template("produccion/valorizacion.html", periodo=periodo, filtro=filtro, acts=lista,
                           n_total=len(acts), n_valorizadas=len(valorizadas), total=total, partidas=partidas,
                           bloqueo=_expediente_bloqueante(periodo))


@bp.route("/valorizacion/<int:id_actividad>/partida", methods=["POST"])
@requiere("valorizacion")
def valorizacion_agregar(id_actividad):
    act = db.get_or_404(Actividad, id_actividad)
    periodo = request.form.get("periodo")
    if act.estado != EST_APROBADO:  # RN-10
        flash("Solo se valorizan actividades aprobadas y aún no consolidadas (RN-10).", "danger")
        return redirect(url_for("produccion.valorizacion", periodo=periodo))
    partida = db.session.get(Partida, a_int(request.form.get("id_partida"), 0))
    metrado = a_decimal(request.form.get("metrado"))
    if not partida or partida not in _partidas_vigentes(act.fecha_fin or act.fecha_inicio):
        flash("Seleccione una partida vigente del catálogo.", "danger")
    elif metrado is None or metrado <= 0:
        flash("El metrado debe ser mayor que cero.", "danger")
    else:
        act.partidas.append(ActividadPartida(id_partida=partida.id_partida, metrado=metrado,
                                             precio_unitario_aplicado=partida.precio_unitario,
                                             importe=(metrado * partida.precio_unitario).quantize(Decimal("0.01"))))
        db.session.commit()
        flash(f"{act.orden.numero}: partida {partida.codigo} aplicada.", "success")
    return redirect(url_for("produccion.valorizacion", periodo=periodo) + f"#act-{act.id_actividad}")


@bp.route("/valorizacion/partida/<int:id_ap>", methods=["POST"])
@requiere("valorizacion")
def valorizacion_editar(id_ap):
    ap = db.get_or_404(ActividadPartida, id_ap)
    act = ap.actividad
    periodo = request.form.get("periodo")
    if act.estado != EST_APROBADO:
        flash("La actividad ya fue consolidada; su valorización no puede modificarse.", "danger")
    elif request.form.get("accion") == "eliminar":
        act.partidas.remove(ap)
        db.session.commit()
        flash("Partida retirada.", "info")
    else:
        metrado = a_decimal(request.form.get("metrado"))
        if metrado is None or metrado <= 0:
            flash("El metrado debe ser mayor que cero.", "danger")
        else:
            ap.metrado = metrado
            ap.importe = (metrado * ap.precio_unitario_aplicado).quantize(Decimal("0.01"))
            db.session.commit()
            flash("Metrado actualizado.", "success")
    return redirect(url_for("produccion.valorizacion", periodo=periodo) + f"#act-{act.id_actividad}")


# ---------------------------------------------------------------------------
# Consolidación
# ---------------------------------------------------------------------------
@bp.route("/consolidacion")
@requiere("valorizacion")
def consolidacion():
    periodo = validar_periodo(request.args.get("periodo") or periodo_actual())
    acts = _acts_periodo(periodo)
    filas = []
    for a in acts:
        if a.estado == EST_CONSOLIDADO:
            continue
        motivo = None
        if a.estado != EST_APROBADO:
            obs = a.observacion_pendiente
            motivo = (f"Observada: {obs.tipo.nombre}" if obs else
                      f"No aprobada ({ESTADO_ACTIVIDAD_ETIQUETA[a.estado][0].lower()})")
        elif not a.partidas:
            motivo = "Sin partida asignada en la valorización"
        filas.append((a, motivo))
    generado = Expediente.query.filter_by(periodo=periodo, estado="GENERADO").first()
    incluibles = [a for a, m in filas if not m]
    return render_template("produccion/consolidacion.html", periodo=periodo, filas=filas, generado=generado,
                           bloqueo=_expediente_bloqueante(periodo),
                           total_incluible=sum((a.importe_total for a in incluibles), Decimal("0")),
                           n_incluibles=len(incluibles),
                           expedientes=Expediente.query.filter_by(periodo=periodo).all())


@bp.route("/consolidacion", methods=["POST"])
@requiere("valorizacion")
def consolidar():
    periodo = validar_periodo(request.form.get("periodo"))
    if _expediente_bloqueante(periodo):
        flash("El periodo ya fue presentado al cliente y no admite nuevas actividades (RN-11).", "danger")
        return redirect(url_for("produccion.consolidacion", periodo=periodo))
    ids = {a_int(x) for x in request.form.getlist("actividades")}
    acts = [a for a in _acts_periodo(periodo, [EST_APROBADO]) if a.id_actividad in ids and a.partidas]
    if not acts:
        flash("Seleccione al menos una actividad aprobada y valorizada.", "warning")
        return redirect(url_for("produccion.consolidacion", periodo=periodo))
    exp = Expediente.query.filter_by(periodo=periodo, estado="GENERADO").first()
    if not exp:
        n = Expediente.query.filter_by(periodo=periodo).count() + 1
        exp = Expediente(codigo=f"EXP-{periodo.replace('-', '')}-{n:02d}", periodo=periodo,
                         id_usuario_genera=current_user.id_usuario, fecha_generacion=datetime.now())
        db.session.add(exp)
        db.session.flush()
    try:
        for a in acts:
            cambiar_estado(a, EST_CONSOLIDADO, current_user, f"Incluida en {exp.codigo}")
            a.expediente = exp
    except TransicionInvalida as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("produccion.consolidacion", periodo=periodo))
    db.session.flush()
    exp.recalcular_importe()
    db.session.commit()
    flash(f"{len(acts)} actividad(es) consolidadas en {exp.codigo}.", "success")
    return redirect(url_for("produccion.expediente", id_expediente=exp.id_expediente))


# ---------------------------------------------------------------------------
# Expedientes
# ---------------------------------------------------------------------------
@bp.route("/expedientes")
@requiere("exportar")
def expedientes():
    lista = Expediente.query.order_by(Expediente.periodo.desc(), Expediente.codigo.desc()).all()
    return render_template("produccion/expedientes.html", lista=lista)


@bp.route("/expedientes/<int:id_expediente>")
@requiere("exportar")
def expediente(id_expediente):
    exp = db.get_or_404(Expediente, id_expediente)
    return render_template("produccion/expediente.html", exp=exp,
                           tipos_obs=TipoObservacion.query.filter_by(estado=True).order_by(TipoObservacion.nombre).all())


@bp.route("/expedientes/<int:id_expediente>/accion", methods=["POST"])
@requiere("valorizacion")
def expediente_accion(id_expediente):
    exp = db.get_or_404(Expediente, id_expediente)
    accion = request.form.get("accion")
    if accion == "remitir" and exp.estado == "GENERADO":
        exp.estado, exp.fecha_remision = "REMITIDO", datetime.now()
        exp.id_usuario_aprueba = current_user.id_usuario
        flash("Expediente remitido al cliente. El periodo queda cerrado (RN-11).", "success")
    elif accion == "observacion" and exp.estado in ("REMITIDO", "OBSERVADO"):
        tipo = db.session.get(TipoObservacion, a_int(request.form.get("id_tipo_observacion"), 0))
        detalle = (request.form.get("descripcion") or "").strip()
        if not tipo or not detalle:
            flash("Indique el motivo y la descripción de la observación (RN-08).", "danger")
            return redirect(url_for("produccion.expediente", id_expediente=exp.id_expediente))
        db.session.add(Observacion(expediente=exp, id_tipo_observacion=tipo.id_tipo_observacion,
                                   id_usuario_atiende=current_user.id_usuario, ambito="CLIENTE",
                                   descripcion=detalle[:400]))
        exp.estado = "OBSERVADO"
        flash("Observación del cliente registrada.", "warning")
    elif accion == "subsanar":
        obs = Observacion.query.filter_by(id_observacion=a_int(request.form.get("id_observacion"), 0),
                                          id_expediente=exp.id_expediente).first_or_404()
        obs.estado, obs.fecha_subsanacion = "SUBSANADA", datetime.now()
        flash("Observación marcada como subsanada.", "success")
    elif accion == "conforme" and exp.estado in ("REMITIDO", "OBSERVADO"):
        if any(o.estado == "PENDIENTE" for o in exp.observaciones):
            flash("Hay observaciones del cliente pendientes de subsanar.", "danger")
            return redirect(url_for("produccion.expediente", id_expediente=exp.id_expediente))
        exp.estado = "CONFORME"
        flash("Expediente marcado como conforme.", "success")
    else:
        flash("Acción no permitida en el estado actual del expediente.", "danger")
    db.session.commit()
    return redirect(url_for("produccion.expediente", id_expediente=exp.id_expediente))


# ---------------------------------------------------------------------------
# Exportación
# ---------------------------------------------------------------------------
MODULOS = [
    ("resumen", "Resumen de actividades"),
    ("materiales", "Detalle de materiales"),
    ("mediciones", "Detalle de mediciones"),
    ("valorizacion", "Valorización"),
    ("evidencias", "Índice de evidencias"),
]


def _tablas(exp, modulos):
    acts = exp.actividades
    t = {}
    if "resumen" in modulos:
        t["resumen"] = (["Actividad", "Orden", "Ticket", "Subestación", "Denominación", "Sector", "Alimentador",
                         "Tipo de trabajo", "Cuadrilla", "Inicio", "Término", "Duración (h)", "Descripción",
                         "Importe (S/)"],
                        [[a.codigo, a.orden.numero, a.orden.ticket_origen, a.subestacion.codigo,
                          a.subestacion.denominacion, a.subestacion.sector.nombre, a.subestacion.alimentador,
                          a.orden.tipo_trabajo.nombre, a.orden.cuadrilla.codigo if a.orden.cuadrilla else "",
                          a.fecha_inicio, a.fecha_fin, a.duracion_horas, a.descripcion, float(a.importe_total)]
                         for a in acts])
    if "materiales" in modulos:
        t["materiales"] = (["Orden", "Subestación", "Código", "Material", "Unidad", "Cantidad", "Movimiento"],
                           [[a.orden.numero, a.subestacion.codigo, m.material.codigo, m.material.denominacion,
                             m.material.unidad.codigo, float(m.cantidad), "Retirado" if m.es_retirado else "Instalado"]
                            for a in acts for m in a.materiales])
    if "mediciones" in modulos:
        t["mediciones"] = (["Orden", "Subestación", "Parámetro", "Valor", "Unidad", "Rango", "Conforme"],
                           [[a.orden.numero, a.subestacion.codigo, m.tipo.nombre, float(m.valor),
                             m.tipo.unidad.codigo, m.tipo.rango_texto, "Sí" if m.conforme else "No"]
                            for a in acts for m in sorted(a.mediciones, key=lambda x: x.tipo.orden)])
    if "valorizacion" in modulos:
        t["valorizacion"] = (["Orden", "Subestación", "Partida", "Descripción", "Unidad", "Metrado",
                              "Precio unitario (S/)", "Importe (S/)"],
                             [[a.orden.numero, a.subestacion.codigo, p.partida.codigo, p.partida.descripcion,
                               p.partida.unidad.codigo, float(p.metrado), float(p.precio_unitario_aplicado),
                               float(p.importe)] for a in acts for p in a.partidas])
    if "evidencias" in modulos:
        t["evidencias"] = (["Orden", "Subestación", "Tipo de evidencia", "Archivo", "Fecha de captura", "Latitud",
                            "Longitud", "SHA-256"],
                           [[a.orden.numero, a.subestacion.codigo, e.tipo.nombre, e.ruta_archivo, e.fecha_captura,
                             float(e.latitud) if e.latitud is not None else None,
                             float(e.longitud) if e.longitud is not None else None, e.hash_archivo]
                            for a in acts for e in a.evidencias])
    return t


@bp.route("/expedientes/<int:id_expediente>/exportar", methods=["GET", "POST"])
@requiere("exportar")
def exportar(id_expediente):
    exp = db.get_or_404(Expediente, id_expediente)
    if request.method == "GET":
        volumen = {k: len(v[1]) for k, v in _tablas(exp, [m for m, _ in MODULOS]).items()}
        return render_template("produccion/exportar.html", exp=exp, modulos=MODULOS, volumen=volumen)

    modulos = [m for m in request.form.getlist("modulos") if m in dict(MODULOS)]
    formato = request.form.get("formato", "xlsx")
    if not modulos:
        flash("Seleccione al menos un módulo.", "warning")
        return redirect(url_for("produccion.exportar", id_expediente=exp.id_expediente))
    tablas = _tablas(exp, modulos)
    registrar_bitacora("EXPORT", "expediente", exp.id_expediente, {"formato": formato, "modulos": modulos})
    db.session.commit()

    if formato == "csv":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for clave, (cab, filas) in tablas.items():
                s = io.StringIO()
                w = csv.writer(s, delimiter=";")
                w.writerow(cab)
                for f in filas:
                    w.writerow(["" if v is None else (v.strftime("%Y-%m-%d %H:%M") if isinstance(v, datetime)
                                                       else v) for v in f])
                z.writestr(f"{exp.codigo}_{clave}.csv", "﻿" + s.getvalue())
        buf.seek(0)
        return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=f"{exp.codigo}_csv.zip")

    wb = Workbook()
    ws = wb.active
    ws.title = "Expediente"
    cab_fill = PatternFill("solid", fgColor="0F2A4A")
    ws.append([current_app_empresa()])
    ws.append(["Expediente", exp.codigo])
    ws.append(["Periodo", exp.periodo])
    ws.append(["Actividades", len(exp.actividades)])
    ws.append(["Importe total (S/)", float(exp.importe_total)])
    ws.append(["Estado", exp.estado])
    ws.append(["Generado", exp.fecha_generacion.strftime("%d/%m/%Y %H:%M")])
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 30
    nombres = dict(MODULOS)
    for clave, (cab, filas) in tablas.items():
        hoja = wb.create_sheet(nombres[clave][:31])
        hoja.append(cab)
        for c in hoja[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = cab_fill
            c.alignment = Alignment(vertical="center", wrap_text=True)
        for f in filas:
            hoja.append(f)
        for i, titulo in enumerate(cab, 1):
            ancho = max([len(str(titulo))] + [len(str(f[i - 1] or "")) for f in filas[:200]])
            hoja.column_dimensions[get_column_letter(i)].width = min(max(ancho + 2, 10), 50)
        for fila in hoja.iter_rows(min_row=2):
            for c in fila:
                if isinstance(c.value, datetime):
                    c.number_format = "dd/mm/yyyy hh:mm"
                elif isinstance(c.value, float) and ("S/" in str(cab[c.column - 1])):
                    c.number_format = "#,##0.00"
        hoja.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"{exp.codigo}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def current_app_empresa():
    from flask import current_app
    return f"{current_app.config['EMPRESA']} — Consolidado para {current_app.config['CLIENTE']}"


@bp.app_template_global()
def periodos_menu(n=12):
    from ..services.util import periodos_previos
    return list(reversed(periodos_previos(periodo_actual(), n)))
