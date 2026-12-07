"""Administración: PT-17 Usuarios y perfiles, PT-18 Catálogos, PT-19 Órdenes y
PT-20 Bitácora de operaciones."""
import csv
import io
import re
from datetime import datetime, timedelta

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..audit import registrar_bitacora
from ..extensions import db
from ..models import (ESTADO_ORDEN_ETIQUETA, Bitacora, Cuadrilla, Material, OrdenMantenimiento, Partida, Rol,
                      Sector, Subestacion, TipoDocumentoSeguridad, TipoEvidencia, TipoMedicion,
                      TipoObservacion, TipoTrabajo, UnidadMedida, Usuario)
from ..permisos import requiere
from ..services.util import a_decimal, a_fecha, a_int

bp = Blueprint("admin", __name__, url_prefix="/admin")


# ===========================================================================
# Usuarios y perfiles
# ===========================================================================
@bp.route("/usuarios")
@requiere("usuarios")
def usuarios():
    id_rol = a_int(request.args.get("rol"))
    estado = request.args.get("estado", "")
    texto = (request.args.get("q") or "").strip()
    q = Usuario.query
    if id_rol:
        q = q.filter(Usuario.id_rol == id_rol)
    if estado in ("1", "0"):
        q = q.filter(Usuario.estado.is_(estado == "1"))
    if texto:
        like = f"%{texto}%"
        q = q.filter(db.or_(Usuario.nombres.ilike(like), Usuario.apellidos.ilike(like), Usuario.dni.ilike(like),
                            Usuario.usuario.ilike(like), Usuario.correo.ilike(like)))
    roles = Rol.query.order_by(Rol.id_rol).all()
    conteo_rol = dict(db.session.query(Usuario.id_rol, func.count()).group_by(Usuario.id_rol).all())
    conteo_estado = dict(db.session.query(Usuario.estado, func.count()).group_by(Usuario.estado).all())
    return render_template("admin/usuarios.html", lista=q.order_by(Usuario.apellidos).all(), roles=roles,
                           conteo_rol=conteo_rol, conteo_estado=conteo_estado, f_rol=id_rol, f_estado=estado,
                           texto=texto, total=Usuario.query.count())


@bp.route("/usuarios/nuevo", methods=["GET", "POST"])
@bp.route("/usuarios/<int:id_usuario>", methods=["GET", "POST"])
@requiere("usuarios")
def usuario_form(id_usuario=None):
    u = db.get_or_404(Usuario, id_usuario) if id_usuario else Usuario(estado=True)
    roles = Rol.query.order_by(Rol.id_rol).all()
    cuadrillas = Cuadrilla.query.filter_by(estado=True).order_by(Cuadrilla.codigo).all()
    if request.method == "POST":
        f = request.form
        errores = []
        datos = {k: (f.get(k) or "").strip() for k in ("nombres", "apellidos", "dni", "correo", "usuario",
                                                         "cargo", "matricula")}
        if not datos["nombres"] or not datos["apellidos"]:
            errores.append("Nombres y apellidos son obligatorios.")
        if not re.fullmatch(r"\d{8}", datos["dni"]):
            errores.append("El DNI debe tener 8 dígitos.")
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", datos["usuario"]):
            errores.append("El usuario debe tener entre 3 y 40 caracteres (letras, números, . _ -).")
        if datos["correo"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", datos["correo"]):
            errores.append("El correo no es válido.")
        rol = db.session.get(Rol, a_int(f.get("id_rol"), 0))
        if not rol:
            errores.append("Seleccione un perfil.")
        clave = f.get("contrasena") or ""
        if not id_usuario and len(clave) < 8:
            errores.append("La contraseña inicial debe tener al menos 8 caracteres.")
        if id_usuario and clave and len(clave) < 8:
            errores.append("La nueva contraseña debe tener al menos 8 caracteres.")
        if id_usuario == current_user.id_usuario and (rol and rol.nombre != "ADMINISTRADOR" or not f.get("estado")):
            errores.append("No puede quitarse el perfil de administrador ni desactivar su propia cuenta.")
        if not errores:
            for k in ("nombres", "apellidos", "dni", "usuario", "cargo", "matricula"):
                setattr(u, k, datos[k] or None)
            u.correo = datos["correo"] or None
            u.id_rol = rol.id_rol
            u.id_cuadrilla = a_int(f.get("id_cuadrilla")) if rol.nombre == "TECNICO_CAMPO" else None
            u.estado = bool(f.get("estado"))
            if clave:
                u.set_password(clave)
            if not id_usuario:
                db.session.add(u)
            try:
                db.session.commit()
                flash("Usuario guardado.", "success")
                return redirect(url_for("admin.usuarios"))
            except IntegrityError:
                db.session.rollback()
                errores.append("Ya existe un usuario con ese DNI, nombre de usuario o correo.")
        for e in errores:
            flash(e, "danger")
        return render_template("admin/usuario_form.html", u=u, roles=roles, cuadrillas=cuadrillas, datos=f)
    return render_template("admin/usuario_form.html", u=u, roles=roles, cuadrillas=cuadrillas, datos=None)


@bp.route("/usuarios/<int:id_usuario>/estado", methods=["POST"])
@requiere("usuarios")
def usuario_estado(id_usuario):
    u = db.get_or_404(Usuario, id_usuario)
    if u.id_usuario == current_user.id_usuario:
        flash("No puede desactivar su propia cuenta.", "danger")
    else:
        u.estado = not u.estado
        db.session.commit()
        flash(f"Usuario {'activado' if u.estado else 'desactivado'}.", "info")
    return redirect(url_for("admin.usuarios"))


# ===========================================================================
# Catálogos (genérico). Los registros no se eliminan: se marcan no vigentes.
# ===========================================================================
def _opciones(modelo, orden, etiqueta=str):
    def f():
        return [(getattr(o, modelo.__mapper__.primary_key[0].key), etiqueta(o))
                for o in modelo.query.order_by(orden).all()]
    return f


CATALOGOS = {
    "materiales": {
        "modelo": Material, "titulo": "Materiales", "orden": Material.codigo,
        "buscar": [Material.codigo, Material.denominacion, Material.denominacion_alterna],
        "columnas": [("codigo", "Código"), ("denominacion", "Denominación oficial"),
                     ("denominacion_alterna", "Denominaciones alternas"), ("unidad", "Unidad")],
        "campos": [("codigo", "Código", "text", True, 20), ("denominacion", "Denominación oficial", "text", True, 150),
                   ("denominacion_alterna", "Denominaciones alternas (separadas por coma)", "text", False, 300),
                   ("especificacion", "Especificación técnica", "text", False, 200),
                   ("id_unidad", "Unidad de medida", "fk", True, _opciones(UnidadMedida, UnidadMedida.codigo))],
    },
    "subestaciones": {
        "modelo": Subestacion, "titulo": "Subestaciones", "orden": Subestacion.codigo,
        "buscar": [Subestacion.codigo, Subestacion.denominacion, Subestacion.alimentador],
        "columnas": [("codigo", "Código"), ("denominacion", "Denominación"), ("tipo_estructura", "Estructura"),
                     ("potencia_kva", "kVA"), ("alimentador", "Alimentador"), ("sector", "Sector")],
        "campos": [("codigo", "Código", "text", True, 20), ("denominacion", "Denominación", "text", True, 120),
                   ("tipo_estructura", "Tipo de estructura", "text", False, 30),
                   ("potencia_kva", "Potencia (kVA)", "decimal", False, None),
                   ("alimentador", "Alimentador", "text", False, 40),
                   ("nivel_tension", "Nivel de tensión", "text", False, 30),
                   ("direccion", "Dirección", "text", False, 200),
                   ("id_sector", "Sector", "fk", True, _opciones(Sector, Sector.nombre)),
                   ("latitud", "Latitud", "decimal", False, None), ("longitud", "Longitud", "decimal", False, None)],
    },
    "partidas": {
        "modelo": Partida, "titulo": "Partidas contractuales", "orden": Partida.codigo,
        "buscar": [Partida.codigo, Partida.descripcion],
        "columnas": [("codigo", "Código"), ("descripcion", "Descripción"), ("unidad", "Unidad"),
                     ("precio_unitario", "P. unitario (S/)"), ("fecha_vigencia_inicio", "Vigente desde"),
                     ("fecha_vigencia_fin", "Vigente hasta")],
        "campos": [("codigo", "Código", "text", True, 20), ("descripcion", "Descripción", "text", True, 200),
                   ("id_unidad", "Unidad", "fk", True, _opciones(UnidadMedida, UnidadMedida.codigo)),
                   ("precio_unitario", "Precio unitario (S/)", "decimal", True, None),
                   ("fecha_vigencia_inicio", "Vigencia desde", "date", True, None),
                   ("fecha_vigencia_fin", "Vigencia hasta", "date", False, None)],
    },
    "sectores": {
        "modelo": Sector, "titulo": "Sectores", "orden": Sector.nombre, "buscar": [Sector.nombre],
        "columnas": [("nombre", "Nombre"), ("descripcion", "Descripción")],
        "campos": [("nombre", "Nombre", "text", True, 60), ("descripcion", "Descripción", "text", False, 150)],
    },
    "cuadrillas": {
        "modelo": Cuadrilla, "titulo": "Cuadrillas", "orden": Cuadrilla.codigo, "buscar": [Cuadrilla.codigo],
        "columnas": [("codigo", "Código"), ("nombre", "Nombre")],
        "campos": [("codigo", "Código", "text", True, 10), ("nombre", "Nombre", "text", False, 60)],
    },
    "unidades": {
        "modelo": UnidadMedida, "titulo": "Unidades de medida", "orden": UnidadMedida.codigo,
        "buscar": [UnidadMedida.codigo, UnidadMedida.nombre],
        "columnas": [("codigo", "Código"), ("nombre", "Nombre")],
        "campos": [("codigo", "Código", "text", True, 10), ("nombre", "Nombre", "text", True, 40)],
    },
    "tipos-trabajo": {
        "modelo": TipoTrabajo, "titulo": "Tipos de trabajo", "orden": TipoTrabajo.nombre,
        "buscar": [TipoTrabajo.nombre], "columnas": [("nombre", "Nombre")],
        "campos": [("nombre", "Nombre", "text", True, 100)],
    },
    "tipos-evidencia": {
        "modelo": TipoEvidencia, "titulo": "Tipos de evidencia", "orden": TipoEvidencia.orden,
        "buscar": [TipoEvidencia.nombre],
        "columnas": [("codigo", "Código"), ("nombre", "Momento del trabajo"), ("obligatoria", "Obligatoria"),
                     ("orden", "Orden")],
        "campos": [("codigo", "Código", "text", False, 10), ("nombre", "Nombre", "text", True, 60),
                   ("descripcion", "Qué sustenta", "text", False, 150),
                   ("obligatoria", "Obligatoria para enviar el registro", "bool", False, None),
                   ("orden", "Orden", "int", True, None)],
    },
    "tipos-documento": {
        "modelo": TipoDocumentoSeguridad, "titulo": "Documentos de seguridad", "orden": TipoDocumentoSeguridad.orden,
        "buscar": [TipoDocumentoSeguridad.nombre],
        "columnas": [("nombre", "Documento"), ("norma_referencia", "Referencia"), ("obligatorio", "Obligatorio")],
        "campos": [("nombre", "Nombre", "text", True, 80), ("norma_referencia", "Norma / referencia", "text", False, 120),
                   ("obligatorio", "Obligatorio para enviar el registro", "bool", False, None),
                   ("orden", "Orden", "int", True, None)],
    },
    "tipos-medicion": {
        "modelo": TipoMedicion, "titulo": "Parámetros de medición", "orden": TipoMedicion.orden,
        "buscar": [TipoMedicion.nombre],
        "columnas": [("nombre", "Parámetro"), ("unidad", "Unidad"), ("valor_min", "Mínimo"),
                     ("valor_max", "Máximo"), ("obligatoria", "Obligatoria")],
        "campos": [("nombre", "Parámetro", "text", True, 80),
                   ("id_unidad", "Unidad", "fk", True, _opciones(UnidadMedida, UnidadMedida.codigo)),
                   ("valor_min", "Valor mínimo admisible", "decimal", False, None),
                   ("valor_max", "Valor máximo admisible", "decimal", False, None),
                   ("referencia", "Referencia normativa", "text", False, 120),
                   ("obligatoria", "Obligatoria para enviar el registro", "bool", False, None),
                   ("orden", "Orden", "int", True, None)],
    },
    "tipos-observacion": {
        "modelo": TipoObservacion, "titulo": "Motivos de observación", "orden": TipoObservacion.nombre,
        "buscar": [TipoObservacion.nombre], "columnas": [("nombre", "Motivo")],
        "campos": [("nombre", "Motivo", "text", True, 100)],
    },
}


def _cat(clave):
    c = CATALOGOS.get(clave)
    if not c:
        abort(404)
    return c


@bp.route("/catalogos/")
@bp.route("/catalogos/<clave>")
@requiere("catalogos")
def catalogos(clave="materiales"):
    c = _cat(clave)
    modelo = c["modelo"]
    texto = (request.args.get("q") or "").strip()
    estado = request.args.get("estado", "")
    q = modelo.query
    if texto:
        q = q.filter(db.or_(*[col.ilike(f"%{texto}%") for col in c["buscar"]]))
    if estado in ("1", "0"):
        q = q.filter(modelo.estado.is_(estado == "1"))
    pk = modelo.__mapper__.primary_key[0].key
    resumen = {
        "materiales": Material.query.filter_by(estado=True).count(),
        "subestaciones": Subestacion.query.filter_by(estado=True).count(),
        "partidas": Partida.query.filter_by(estado=True).count(),
        "alternas": Material.query.filter(Material.denominacion_alterna.isnot(None),
                                          Material.denominacion_alterna != "").count(),
    }
    return render_template("admin/catalogos.html", c=c, clave=clave, catalogos=CATALOGOS, lista=q.order_by(c["orden"]).all(),
                           pk=pk, texto=texto, estado=estado, resumen=resumen)


@bp.route("/catalogos/<clave>/nuevo", methods=["GET", "POST"])
@bp.route("/catalogos/<clave>/<int:id_reg>", methods=["GET", "POST"])
@requiere("catalogos")
def catalogo_form(clave, id_reg=None):
    c = _cat(clave)
    modelo = c["modelo"]
    obj = db.get_or_404(modelo, id_reg) if id_reg else modelo(estado=True)
    opciones = {n: extra() for n, _, tipo, _, extra in c["campos"] if tipo == "fk"}
    if request.method == "POST":
        errores = []
        for nombre, etiqueta, tipo, requerido, extra in c["campos"]:
            crudo = (request.form.get(nombre) or "").strip()
            if tipo == "bool":
                setattr(obj, nombre, bool(request.form.get(nombre)))
                continue
            if requerido and not crudo:
                errores.append(f"{etiqueta} es obligatorio.")
                continue
            if tipo == "text":
                valor = crudo[:extra] if extra else crudo
                valor = valor or None
            elif tipo == "decimal":
                valor = a_decimal(crudo)
                if crudo and valor is None:
                    errores.append(f"{etiqueta}: número no válido.")
                    continue
            elif tipo == "int":
                valor = a_int(crudo)
            elif tipo == "date":
                valor = a_fecha(crudo)
            elif tipo == "fk":
                valor = a_int(crudo)
                if valor is not None and valor not in {k for k, _ in opciones[nombre]}:
                    errores.append(f"{etiqueta}: opción no válida.")
                    continue
            else:
                valor = crudo
            setattr(obj, nombre, valor)
        obj.estado = bool(request.form.get("estado"))
        if not errores:
            if not id_reg:
                db.session.add(obj)
            try:
                db.session.commit()
                flash("Registro guardado.", "success")
                return redirect(url_for("admin.catalogos", clave=clave))
            except IntegrityError:
                db.session.rollback()
                errores.append("Ya existe un registro con ese código o nombre, o un dato no cumple las reglas.")
        for e in errores:
            flash(e, "danger")
    return render_template("admin/catalogo_form.html", c=c, clave=clave, obj=obj, opciones=opciones,
                           pk=modelo.__mapper__.primary_key[0].key)


@bp.route("/catalogos/<clave>/<int:id_reg>/estado", methods=["POST"])
@requiere("catalogos")
def catalogo_estado(clave, id_reg):
    c = _cat(clave)
    obj = db.get_or_404(c["modelo"], id_reg)
    obj.estado = not obj.estado
    db.session.commit()
    flash("Registro " + ("reactivado." if obj.estado else "marcado como no vigente."), "info")
    return redirect(url_for("admin.catalogos", clave=clave))


# ===========================================================================
# Órdenes de mantenimiento
# ===========================================================================
@bp.route("/ordenes")
@requiere("ordenes")
def ordenes():
    estado = request.args.get("estado", "")
    id_tipo = a_int(request.args.get("tipo"))
    desde, hasta = a_fecha(request.args.get("desde")), a_fecha(request.args.get("hasta"))
    q = OrdenMantenimiento.query
    if estado in ESTADO_ORDEN_ETIQUETA:
        q = q.filter(OrdenMantenimiento.estado == estado)
    if id_tipo:
        q = q.filter(OrdenMantenimiento.id_tipo_trabajo == id_tipo)
    if desde:
        q = q.filter(OrdenMantenimiento.fecha_programada >= desde)
    if hasta:
        q = q.filter(OrdenMantenimiento.fecha_programada <= hasta)
    lista = q.order_by(OrdenMantenimiento.fecha_programada.desc(), OrdenMantenimiento.numero.desc()).all()
    return render_template("admin/ordenes.html", lista=lista, estados=ESTADO_ORDEN_ETIQUETA, f_estado=estado,
                           f_tipo=id_tipo, desde=desde, hasta=hasta,
                           tipos=TipoTrabajo.query.order_by(TipoTrabajo.nombre).all(),
                           cuadrillas=Cuadrilla.query.filter_by(estado=True).order_by(Cuadrilla.codigo).all())


@bp.route("/ordenes/nueva", methods=["GET", "POST"])
@bp.route("/ordenes/<int:id_om>", methods=["GET", "POST"])
@requiere("ordenes")
def orden_form(id_om=None):
    om = db.get_or_404(OrdenMantenimiento, id_om) if id_om else OrdenMantenimiento(estado="PROGRAMADA")
    bloqueada = bool(id_om and om.actividades)
    if request.method == "POST":
        if bloqueada:
            flash("La orden ya tiene registro en campo; solo puede consultarse.", "warning")
            return redirect(url_for("admin.ordenes"))
        f = request.form
        errores = []
        numero = (f.get("numero") or "").strip()[:20]
        fe, fp = a_fecha(f.get("fecha_emision")), a_fecha(f.get("fecha_programada"))
        sub = db.session.get(Subestacion, a_int(f.get("id_subestacion"), 0))
        tipo = db.session.get(TipoTrabajo, a_int(f.get("id_tipo_trabajo"), 0))
        if not numero:
            errores.append("Indique el número de la orden.")
        if not fe or not fp:
            errores.append("Indique la fecha de emisión y la fecha programada.")
        elif fp < fe:
            errores.append("La fecha programada no puede ser anterior a la emisión.")
        if not sub or not sub.estado:
            errores.append("Seleccione una subestación vigente.")
        if not tipo:
            errores.append("Seleccione el tipo de trabajo.")
        if not errores:
            om.numero, om.fecha_emision, om.fecha_programada = numero, fe, fp
            om.ticket_origen = (f.get("ticket_origen") or "").strip()[:30] or None
            om.turno = (f.get("turno") or "").strip()[:30] or None
            om.protocolo = (f.get("protocolo") or "").strip()[:60] or None
            om.indicaciones = (f.get("indicaciones") or "").strip()[:400] or None
            om.id_subestacion, om.id_tipo_trabajo = sub.id_subestacion, tipo.id_tipo_trabajo
            om.id_cuadrilla = a_int(f.get("id_cuadrilla"))
            om.estado = "ASIGNADA" if om.id_cuadrilla else "PROGRAMADA"
            if not id_om:
                om.id_usuario_responsable = current_user.id_usuario
                db.session.add(om)
            try:
                db.session.commit()
                flash(f"Orden {om.numero} guardada.", "success")
                return redirect(url_for("admin.ordenes"))
            except IntegrityError:
                db.session.rollback()
                errores.append("Ya existe una orden con ese número.")
        for e in errores:
            flash(e, "danger")
    return render_template("admin/orden_form.html", om=om, bloqueada=bloqueada,
                           subestaciones=Subestacion.query.filter_by(estado=True).order_by(Subestacion.codigo).all(),
                           tipos=TipoTrabajo.query.filter_by(estado=True).order_by(TipoTrabajo.nombre).all(),
                           cuadrillas=Cuadrilla.query.filter_by(estado=True).order_by(Cuadrilla.codigo).all())


@bp.route("/ordenes/<int:id_om>/asignar", methods=["POST"])
@requiere("ordenes")
def orden_asignar(id_om):
    om = db.get_or_404(OrdenMantenimiento, id_om)
    if om.actividades:
        flash("La orden ya está en ejecución; no se puede reasignar.", "warning")
    else:
        cuad = db.session.get(Cuadrilla, a_int(request.form.get("id_cuadrilla"), 0))
        if request.form.get("accion") == "anular":
            om.estado = "ANULADA"
            flash(f"Orden {om.numero} anulada.", "info")
        elif cuad:
            om.id_cuadrilla, om.estado = cuad.id_cuadrilla, "ASIGNADA"
            flash(f"Orden {om.numero} asignada a la cuadrilla {cuad.codigo}.", "success")
        else:
            flash("Seleccione una cuadrilla.", "warning")
        db.session.commit()
    return redirect(request.referrer or url_for("admin.ordenes"))


# ===========================================================================
# Bitácora
# ===========================================================================
def _filtro_bitacora():
    f = {"desde": a_fecha(request.args.get("desde")), "hasta": a_fecha(request.args.get("hasta")),
         "usuario": a_int(request.args.get("usuario")), "modulo": request.args.get("modulo", ""),
         "operacion": request.args.get("operacion", ""), "tabla": request.args.get("tabla", ""),
         "registro": (request.args.get("registro") or "").strip()}
    q = Bitacora.query
    if f["desde"]:
        q = q.filter(Bitacora.fecha >= datetime.combine(f["desde"], datetime.min.time()))
    if f["hasta"]:
        q = q.filter(Bitacora.fecha < datetime.combine(f["hasta"], datetime.min.time()) + timedelta(days=1))
    if f["usuario"]:
        q = q.filter(Bitacora.id_usuario == f["usuario"])
    if f["modulo"]:
        q = q.filter(Bitacora.modulo == f["modulo"])
    if f["operacion"]:
        q = q.filter(Bitacora.operacion == f["operacion"])
    if f["tabla"]:
        q = q.filter(Bitacora.tabla_afectada == f["tabla"])
    if f["registro"]:
        q = q.filter(Bitacora.id_registro == f["registro"])
    return q.order_by(Bitacora.fecha.desc(), Bitacora.id_bitacora.desc()), f


@bp.route("/bitacora")
@requiere("bitacora")
def bitacora():
    q, f = _filtro_bitacora()
    pag = q.paginate(page=a_int(request.args.get("page"), 1), per_page=30, error_out=False)
    modulos = [m for (m,) in db.session.query(Bitacora.modulo).distinct().order_by(Bitacora.modulo) if m]
    tablas = [t for (t,) in db.session.query(Bitacora.tabla_afectada).distinct().order_by(Bitacora.tabla_afectada)]
    return render_template("admin/bitacora.html", pag=pag, f=f, modulos=modulos, tablas=tablas,
                           usuarios=Usuario.query.order_by(Usuario.apellidos).all(),
                           operaciones=["INSERT", "UPDATE", "DELETE", "LOGIN", "LOGOUT", "EXPORT"])


@bp.route("/bitacora.csv")
@requiere("bitacora")
def bitacora_csv():
    q, _ = _filtro_bitacora()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Fecha", "Usuario", "Módulo", "Operación", "Tabla", "Registro", "IP", "Detalle"])
    for b in q.limit(50000):
        w.writerow([b.fecha.strftime("%Y-%m-%d %H:%M:%S"), b.usuario.usuario if b.usuario else "",
                    b.modulo or "", b.operacion, b.tabla_afectada, b.id_registro or "", b.ip or "", b.detalle or ""])
    registrar_bitacora("EXPORT", "bitacora", detalle={"formato": "csv"})
    db.session.commit()
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=bitacora.csv"})
