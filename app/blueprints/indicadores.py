"""PT-16 Tablero de indicadores (CU-19). Indicadores de la Tabla 14 que la
plataforma puede medir con sus propios datos: IND-01, IND-03, IND-04 e IND-06."""
from flask import Blueprint, current_app, render_template, request
from sqlalchemy import func

from ..extensions import db
from ..models import (EST_APROBADO, EST_BORRADOR, EST_CONSOLIDADO, EST_OBSERVADO, Actividad, Expediente,
                      HistorialEstado, Observacion, TipoObservacion)
from ..permisos import requiere
from ..services.registro import evaluar_completitud
from ..services.util import periodo_actual, periodo_texto, periodos_previos, rango_periodo, validar_periodo

bp = Blueprint("indicadores", __name__, url_prefix="/indicadores")


def _ind01(periodo):
    """Horas promedio entre la culminación del trabajo y la remisión del expediente."""
    horas = []
    for exp in Expediente.query.filter(Expediente.periodo == periodo, Expediente.fecha_remision.isnot(None)):
        for a in exp.actividades:
            if a.fecha_fin:
                horas.append((exp.fecha_remision - a.fecha_fin).total_seconds() / 3600)
    return round(sum(horas) / len(horas), 1) if horas else None


def _expedientes(periodo):
    return Expediente.query.filter(Expediente.periodo == periodo, Expediente.fecha_remision.isnot(None)).all()


def _tarjeta(codigo, titulo, valor, unidad, menor_es_mejor=True, nota=""):
    base = current_app.config["LINEA_BASE"].get(codigo)
    variacion, favorable = None, None
    if valor is not None and base not in (None, 0):
        variacion = round((valor - base) / base * 100, 1)
        favorable = variacion <= 0 if menor_es_mejor else variacion >= 0
    return {"codigo": codigo, "titulo": titulo, "valor": valor, "unidad": unidad, "base": base,
            "variacion": variacion, "favorable": favorable, "nota": nota}


@bp.route("/")
@requiere("indicadores")
def tablero():
    periodo = validar_periodo(request.args.get("periodo") or periodo_actual())
    ini, fin = rango_periodo(periodo)

    exps = _expedientes(periodo)
    n_exp = len(exps)
    obs_cliente = [o for e in exps for o in e.observaciones if o.ambito == "CLIENTE"]
    ind03 = round(sum(1 for e in exps if any(o.ambito == "CLIENTE" for o in e.observaciones)) / n_exp * 100, 1) \
        if n_exp else None
    ind04 = round(len(obs_cliente) / n_exp, 2) if n_exp else None

    enviadas = (Actividad.query.filter(Actividad.estado != EST_BORRADOR,
                                       Actividad.fecha_inicio >= ini, Actividad.fecha_inicio < fin).all())
    sin_ev = sum(1 for a in enviadas if not next(r for r in evaluar_completitud(a).reglas if r.codigo == "RV-06").ok)
    ind06 = round(sin_ev / len(enviadas) * 100, 1) if enviadas else None

    tarjetas = [
        _tarjeta("IND-01", "Tiempo de elaboración del informe", _ind01(periodo), "h",
                 nota="Desde la culminación del trabajo hasta la remisión del expediente"),
        _tarjeta("IND-03", "Expedientes observados", ind03, "%", nota=f"{n_exp} expediente(s) remitido(s)"),
        _tarjeta("IND-04", "Observaciones por expediente", ind04, "", nota=f"{len(obs_cliente)} observación(es) del cliente"),
        _tarjeta("IND-06", "Actividades sin evidencia completa", ind06, "%",
                 nota=f"{len(enviadas)} actividad(es) enviadas en el periodo"),
    ]

    # Aprobación en primera instancia (registro interno)
    aprobadas = [a for a in Actividad.query.filter(Actividad.estado.in_([EST_APROBADO, EST_CONSOLIDADO]),
                                                    Actividad.fecha_inicio >= ini, Actividad.fecha_inicio < fin)]
    observadas_ids = {h.id_actividad for h in HistorialEstado.query.filter(
        HistorialEstado.estado_nuevo == EST_OBSERVADO,
        HistorialEstado.id_actividad.in_([a.id_actividad for a in aprobadas] or [-1]))}
    primera = round(sum(1 for a in aprobadas if a.id_actividad not in observadas_ids) / len(aprobadas) * 100, 1) \
        if aprobadas else None

    # Evolución mensual de IND-01 (últimos 6 periodos)
    serie = periodos_previos(periodo, 6)
    evolucion = {"etiquetas": [periodo_texto(p)[:3] + " " + p[2:4] for p in serie],
                 "valores": [_ind01(p) for p in serie], "meta": current_app.config["META_IND01_HORAS"]}

    # Observaciones por causa (internas y del cliente) registradas en el periodo
    causas = (db.session.query(TipoObservacion.nombre, func.count(Observacion.id_observacion))
              .join(Observacion).filter(Observacion.fecha_recepcion >= ini, Observacion.fecha_recepcion < fin)
              .group_by(TipoObservacion.nombre).order_by(func.count(Observacion.id_observacion).desc()).all())
    total_causas = sum(c for _, c in causas)
    causas = [(n, c, round(c / total_causas * 100, 1)) for n, c in causas]

    return render_template("indicadores/tablero.html", periodo=periodo, tarjetas=tarjetas, primera=primera,
                           n_aprobadas=len(aprobadas), evolucion=evolucion, causas=causas)
