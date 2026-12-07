"""Bitácora de operaciones (RNF-10).

Cada INSERT, UPDATE o DELETE hecho por la aplicación sobre las tablas del
modelo queda anotado con el usuario, el módulo, la IP y los campos cambiados.
Se implementa como un listener de SQLAlchemy para que ningún módulo pueda
olvidarse de registrar la operación.
"""
import json
from datetime import date, datetime
from decimal import Decimal

from flask import has_request_context, request
from flask_login import current_user
from sqlalchemy import event, inspect
from sqlalchemy.orm import Mapper, Session

from .extensions import db
from .models import Bitacora

TABLAS_EXCLUIDAS = {"bitacora", "historial_estado"}
CAMPOS_OCULTOS = {"contrasena_hash"}


def _serializable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat(sep=" ", timespec="minutes") if isinstance(v, datetime) else v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def _contexto():
    uid, modulo, ip = None, None, None
    if has_request_context():
        try:
            if current_user and current_user.is_authenticated:
                uid = current_user.id_usuario
        except Exception:  # noqa: BLE001 - durante el login el usuario aún no existe
            uid = None
        modulo = request.blueprint
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()[:45]
    return uid, modulo, ip


def _pk(obj):
    ident = inspect(obj).mapper.primary_key_from_instance(obj)
    if not ident or all(x is None for x in ident):
        return None
    return ",".join(str(x) for x in ident)


def _cambios(obj):
    estado = inspect(obj)
    cambios = {}
    for attr in estado.mapper.column_attrs:
        hist = estado.attrs[attr.key].history
        if hist.has_changes():
            if attr.key in CAMPOS_OCULTOS:
                cambios[attr.key] = "***"
                continue
            antes = hist.deleted[0] if hist.deleted else None
            despues = hist.added[0] if hist.added else None
            cambios[attr.key] = [_serializable(antes), _serializable(despues)]
    return cambios


def _valores(obj):
    estado = inspect(obj)
    return {a.key: ("***" if a.key in CAMPOS_OCULTOS else _serializable(getattr(obj, a.key)))
            for a in estado.mapper.column_attrs}


def registrar_bitacora(operacion, tabla, id_registro=None, detalle=None):
    """Anotación manual para eventos que no son cambios de filas (login, exportación)."""
    uid, modulo, ip = _contexto()
    db.session.add(Bitacora(id_usuario=uid, modulo=modulo, tabla_afectada=tabla,
                            id_registro=str(id_registro) if id_registro is not None else None,
                            operacion=operacion, ip=ip,
                            detalle=json.dumps(detalle, ensure_ascii=False) if detalle else None))


def init_audit(app):
    @event.listens_for(Session, "before_flush")
    def _capturar_cambios(session, flush_context, instances):
        # Los UPDATE se capturan antes del flush, cuando aún existe el historial.
        pendientes = session.info.setdefault("_bitacora", [])
        for obj in session.dirty:
            tabla = getattr(obj, "__tablename__", None)
            if not tabla or tabla in TABLAS_EXCLUIDAS or not session.is_modified(obj):
                continue
            cambios = _cambios(obj)
            if cambios:
                pendientes.append(("UPDATE", tabla, _pk(obj), cambios))
        session.info["_bitacora_nuevos"] = [o for o in session.new
                                            if getattr(o, "__tablename__", None) not in TABLAS_EXCLUIDAS]

    @event.listens_for(Mapper, "after_delete")
    def _borrado(mapper, connection, target):
        # Cubre también las filas eliminadas como huérfanas de una colección.
        tabla = getattr(target, "__tablename__", None)
        if not tabla or tabla in TABLAS_EXCLUIDAS:
            return
        uid, modulo, ip = _contexto()
        connection.execute(Bitacora.__table__.insert(), [{
            "id_usuario": uid, "modulo": modulo, "tabla_afectada": tabla, "id_registro": _pk(target),
            "operacion": "DELETE", "ip": ip, "fecha": datetime.now(),
            "detalle": json.dumps(_valores(target), ensure_ascii=False)[:4000]}])

    @event.listens_for(Session, "after_flush")
    def _escribir(session, flush_context):
        pendientes = session.info.pop("_bitacora", [])
        for obj in session.info.pop("_bitacora_nuevos", []):
            pendientes.append(("INSERT", obj.__tablename__, _pk(obj), _valores(obj)))
        if not pendientes:
            return
        uid, modulo, ip = _contexto()
        filas = [{
            "id_usuario": uid, "modulo": modulo, "tabla_afectada": tabla,
            "id_registro": idr, "operacion": op, "ip": ip,
            "fecha": datetime.now(),
            "detalle": json.dumps(det, ensure_ascii=False)[:4000] if det else None,
        } for op, tabla, idr, det in pendientes]
        session.connection().execute(Bitacora.__table__.insert(), filas)
