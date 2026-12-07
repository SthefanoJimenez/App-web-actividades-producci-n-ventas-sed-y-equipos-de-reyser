"""Reglas de negocio de la actividad.

* Validación de completitud (Tabla 27, RV-01 a RV-08). Se evalúa en el servidor
  (DA-06) y devuelve la relación de faltantes para que la misma verificación
  sirva a la pantalla del técnico y a la bandeja de la oficina.
* Máquina de estados (Tabla 28).
"""
from dataclasses import dataclass, field
from datetime import datetime

from ..extensions import db
from ..models import (EST_APROBADO, EST_BORRADOR, EST_CONSOLIDADO, EST_ENVIADO, EST_OBSERVADO,
                      HistorialEstado, TipoDocumentoSeguridad, TipoEvidencia, TipoMedicion)

PASOS = [
    (1, "Seguridad", "Charla de 5 minutos, PETAR y permiso de trabajo", "campo.paso_seguridad"),
    (2, "Datos técnicos", "Horas de ejecución, descripción y mediciones", "campo.paso_datos"),
    (3, "Materiales", "Materiales instalados y retirados del catálogo", "campo.paso_materiales"),
    (4, "Fotografías", "Evidencias por momento del trabajo", "campo.paso_evidencias"),
    (5, "Validación", "Verificación de completitud y envío a revisión", "campo.paso_validacion"),
]


@dataclass
class Regla:
    codigo: str
    elemento: str
    paso: int
    ok: bool
    detalle: str
    faltantes: list = field(default_factory=list)


@dataclass
class ResultadoCompletitud:
    reglas: list

    @property
    def completo(self):
        return all(r.ok for r in self.reglas)

    @property
    def no_conformes(self):
        return [r for r in self.reglas if not r.ok]

    def paso_ok(self, paso: int) -> bool:
        return all(r.ok for r in self.reglas if r.paso == paso)

    def pendientes_paso(self, paso: int) -> int:
        return sum(max(1, len(r.faltantes)) for r in self.reglas if r.paso == paso and not r.ok)

    def as_dict(self):
        return {
            "completo": self.completo,
            "reglas": [{"codigo": r.codigo, "elemento": r.elemento, "paso": r.paso, "ok": r.ok,
                        "detalle": r.detalle, "faltantes": r.faltantes} for r in self.reglas],
        }


def evaluar_completitud(act) -> ResultadoCompletitud:
    reglas = []

    # RV-01 Documentación de seguridad (RN-02) + participantes de la charla (RN-03)
    tipos_doc = TipoDocumentoSeguridad.query.filter_by(estado=True, obligatorio=True)\
        .order_by(TipoDocumentoSeguridad.orden).all()
    docs = {d.id_tipo_doc: d for d in act.documentos}
    faltan_docs = [t.nombre for t in tipos_doc if t.id_tipo_doc not in docs or not docs[t.id_tipo_doc].ruta_archivo]
    if not act.personal:
        faltan_docs.append("Participantes de la charla de 5 minutos")
    reglas.append(Regla("RV-01", "Documentación de seguridad", 1, not faltan_docs,
                        "Documentos completos y firmados" if not faltan_docs
                        else "Faltan: " + ", ".join(faltan_docs), faltan_docs))

    # RV-02 Datos de la ejecución
    faltan = []
    if not act.fecha_inicio:
        faltan.append("Hora de inicio")
    if not act.fecha_fin:
        faltan.append("Hora de término")
    if not (act.descripcion or "").strip():
        faltan.append("Descripción del trabajo")
    if not act.personal:
        faltan.append("Cuadrilla participante")
    reglas.append(Regla("RV-02", "Datos de la ejecución", 2, not faltan,
                        "Fecha, horas, descripción y cuadrilla registradas" if not faltan
                        else "Falta: " + ", ".join(faltan), faltan))

    # RV-03 Mediciones obligatorias (RN-04)
    req = TipoMedicion.query.filter_by(estado=True, obligatoria=True).order_by(TipoMedicion.orden).all()
    medidas = {m.id_tipo_medicion for m in act.mediciones if m.valor is not None}
    faltan_med = [t.nombre for t in req if t.id_tipo_medicion not in medidas]
    reglas.append(Regla("RV-03", "Mediciones técnicas", 2, not faltan_med,
                        f"{len(medidas)} parámetros registrados" if not faltan_med
                        else f"Faltan {len(faltan_med)} mediciones obligatorias", faltan_med))

    # RV-04 Coherencia de horas
    coherente = not (act.fecha_inicio and act.fecha_fin and act.fecha_fin < act.fecha_inicio)
    detalle = "Hora de término posterior al inicio"
    if act.duracion_horas is not None and coherente:
        detalle += f" · duración {act.duracion_horas:g} h"
    reglas.append(Regla("RV-04", "Coherencia de las horas", 2, coherente,
                        detalle if coherente else "La hora de término es anterior a la de inicio"))

    # RV-05 Materiales
    malos = [am.material.codigo for am in act.materiales if not am.cantidad or am.cantidad <= 0
             or not am.material.unidad]
    instal = sum(1 for m in act.materiales if not m.es_retirado)
    retir = len(act.materiales) - instal
    reglas.append(Regla("RV-05", "Materiales", 3, not malos,
                        f"{instal} instalados · {retir} retirados, del catálogo homologado" if not malos
                        else "Cantidades inválidas en: " + ", ".join(malos), malos))

    # RV-06 Evidencias obligatorias (RN-01)
    tipos_ev = TipoEvidencia.query.filter_by(estado=True, obligatoria=True).order_by(TipoEvidencia.orden).all()
    cargados = {e.id_tipo_evidencia for e in act.evidencias}
    faltan_ev = [t.nombre for t in tipos_ev if t.id_tipo_evidencia not in cargados]
    ok_ev = len(tipos_ev) - len(faltan_ev)
    reglas.append(Regla("RV-06", "Evidencias obligatorias", 4, not faltan_ev,
                        f"{ok_ev} de {len(tipos_ev)} fotografías obligatorias cargadas", faltan_ev))

    # RV-07 Cada evidencia tiene su momento del trabajo
    sin_tipo = [e.nombre_archivo for e in act.evidencias if not e.id_tipo_evidencia]
    reglas.append(Regla("RV-07", "Correspondencia de la evidencia", 4, not sin_tipo,
                        "Todas las fotografías tienen su momento asignado" if not sin_tipo
                        else "Fotografías sin momento asignado", sin_tipo))

    # RV-08 Estado del registro
    ok_estado = act.estado in (EST_BORRADOR, EST_OBSERVADO)
    reglas.append(Regla("RV-08", "Estado del registro", 5, ok_estado,
                        "Registro en borrador, puede enviarse" if ok_estado
                        else "Solo un registro en borrador u observado puede enviarse"))
    return ResultadoCompletitud(reglas)


# ---------------------------------------------------------------------------
# Máquina de estados (Tabla 28)
# ---------------------------------------------------------------------------
TRANSICIONES = {
    EST_BORRADOR: {EST_ENVIADO},
    EST_OBSERVADO: {EST_ENVIADO},
    EST_ENVIADO: {EST_APROBADO, EST_OBSERVADO},
    EST_APROBADO: {EST_CONSOLIDADO},
    EST_CONSOLIDADO: set(),
}


class TransicionInvalida(Exception):
    pass


def cambiar_estado(act, nuevo: str, usuario, comentario: str | None = None):
    anterior = act.estado
    if nuevo not in TRANSICIONES.get(anterior, set()):
        raise TransicionInvalida(f"No se puede pasar de {anterior} a {nuevo}.")
    act.estado = nuevo
    ahora = datetime.now()
    if nuevo == EST_ENVIADO:
        act.fecha_envio = ahora
    elif nuevo == EST_APROBADO:
        act.fecha_aprobacion = ahora
        act.id_usuario_aprueba = usuario.id_usuario
    db.session.add(HistorialEstado(actividad=act, estado_anterior=anterior, estado_nuevo=nuevo,
                                   id_usuario=usuario.id_usuario, fecha=ahora, comentario=comentario))
