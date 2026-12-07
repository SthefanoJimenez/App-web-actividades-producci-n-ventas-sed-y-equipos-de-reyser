"""Modelo de datos de la plataforma.

Sigue el modelo entidad-relación de la Actividad 10 del informe (16 entidades,
3 tablas de asociación y la bitácora). Se añadieron las tablas que las pantallas
aprobadas necesitan y que el diagrama no detallaba; están marcadas con
``[Extensión]`` en su docstring.
"""
from datetime import datetime
from decimal import Decimal

import bcrypt
from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint, func

from .extensions import db

# ---------------------------------------------------------------------------
# Constantes de dominio
# ---------------------------------------------------------------------------
# Estados del registro de la actividad (Tabla 28)
EST_BORRADOR = "BORRADOR"
EST_ENVIADO = "ENVIADO"
EST_OBSERVADO = "OBSERVADO"
EST_APROBADO = "APROBADO"
EST_CONSOLIDADO = "CONSOLIDADO"
ESTADOS_ACTIVIDAD = (EST_BORRADOR, EST_ENVIADO, EST_OBSERVADO, EST_APROBADO, EST_CONSOLIDADO)
ESTADO_ACTIVIDAD_ETIQUETA = {
    EST_BORRADOR: ("En registro", "info"),
    EST_ENVIADO: ("Enviado a revisión", "warning"),
    EST_OBSERVADO: ("Observado", "danger"),
    EST_APROBADO: ("Aprobado", "success"),
    EST_CONSOLIDADO: ("Consolidado", "secondary"),
}

ESTADOS_ORDEN = ("PROGRAMADA", "ASIGNADA", "EN_EJECUCION", "EJECUTADA", "ANULADA")
ESTADO_ORDEN_ETIQUETA = {
    "PROGRAMADA": ("Sin cuadrilla", "warning"),
    "ASIGNADA": ("Asignada", "primary"),
    "EN_EJECUCION": ("En ejecución", "info"),
    "EJECUTADA": ("Ejecutada", "success"),
    "ANULADA": ("Anulada", "secondary"),
}

ESTADOS_EXPEDIENTE = ("GENERADO", "REMITIDO", "OBSERVADO", "CONFORME")
ESTADO_EXPEDIENTE_ETIQUETA = {
    "GENERADO": ("En consolidación", "warning"),
    "REMITIDO": ("Remitido al cliente", "primary"),
    "OBSERVADO": ("Observado por el cliente", "danger"),
    "CONFORME": ("Conforme", "success"),
}

ROL_ADMIN = "ADMINISTRADOR"
ROL_JEFE = "JEFE_AREA"
ROL_TECNICO = "TECNICO_CAMPO"
ROL_OFICINA = "OFICINA_TECNICA"
ROL_CONSULTA = "CONSULTA"


def ahora():
    return datetime.now()


# ---------------------------------------------------------------------------
# 1. Catálogos y acceso
# ---------------------------------------------------------------------------
class Rol(db.Model):
    __tablename__ = "rol"
    id_rol = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(40), nullable=False, unique=True)
    etiqueta = db.Column(db.String(60), nullable=False)
    descripcion = db.Column(db.String(150))

    usuarios = db.relationship("Usuario", back_populates="rol")

    def __str__(self):
        return self.etiqueta


class Sector(db.Model):
    __tablename__ = "sector"
    id_sector = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(60), nullable=False, unique=True)
    descripcion = db.Column(db.String(150))
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    def __str__(self):
        return self.nombre


class Cuadrilla(db.Model):
    """[Extensión] Agrupa a los técnicos para aplicar RN-12 (el técnico solo ve
    las actividades de su cuadrilla) y para asignar las órdenes (PT-19)."""
    __tablename__ = "cuadrilla"
    id_cuadrilla = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    codigo = db.Column(db.String(10), nullable=False, unique=True)
    nombre = db.Column(db.String(60))
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    integrantes = db.relationship("Usuario", back_populates="cuadrilla")

    def __str__(self):
        return f"Cuadrilla {self.codigo}"

    @property
    def integrantes_activos(self):
        return [u for u in self.integrantes if u.estado]


class Usuario(UserMixin, db.Model):
    __tablename__ = "usuario"
    id_usuario = db.Column(db.Integer, primary_key=True)
    id_rol = db.Column(db.SmallInteger, db.ForeignKey("rol.id_rol"), nullable=False)
    id_cuadrilla = db.Column(db.SmallInteger, db.ForeignKey("cuadrilla.id_cuadrilla"))
    nombres = db.Column(db.String(80), nullable=False)
    apellidos = db.Column(db.String(80), nullable=False)
    dni = db.Column(db.String(8), nullable=False, unique=True)
    correo = db.Column(db.String(120), unique=True)
    usuario = db.Column(db.String(40), nullable=False, unique=True)
    contrasena_hash = db.Column(db.String(255), nullable=False,
                                comment="Hash BCrypt. Nunca se almacena la contraseña en claro (RNF-08).")
    cargo = db.Column(db.String(60))
    matricula = db.Column(db.String(20))
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    ultimo_acceso = db.Column(db.DateTime)
    fecha_registro = db.Column(db.DateTime, nullable=False, default=ahora, server_default=func.now())

    rol = db.relationship("Rol", back_populates="usuarios")
    cuadrilla = db.relationship("Cuadrilla", back_populates="integrantes")

    __table_args__ = (CheckConstraint("dni ~ '^[0-9]{8}$'", name="ck_usuario_dni"),)

    # Flask-Login
    def get_id(self):
        return str(self.id_usuario)

    @property
    def is_active(self):
        return bool(self.estado)

    def set_password(self, clave: str):
        self.contrasena_hash = bcrypt.hashpw(clave.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode()

    def check_password(self, clave: str) -> bool:
        try:
            return bcrypt.checkpw(clave.encode("utf-8"), self.contrasena_hash.encode("utf-8"))
        except ValueError:
            return False

    @property
    def nombre_completo(self):
        return f"{self.nombres} {self.apellidos}"

    @property
    def nombre_corto(self):
        ap = (self.apellidos or "").split()
        return f"{self.nombres.split()[0]} {ap[0] if ap else ''}".strip()

    @property
    def iniciales(self):
        return (self.nombres[:1] + self.apellidos[:1]).upper()

    def tiene_rol(self, *roles):
        return self.rol is not None and self.rol.nombre in roles

    def __str__(self):
        return self.nombre_completo


class UnidadMedida(db.Model):
    __tablename__ = "unidad_medida"
    id_unidad = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    codigo = db.Column(db.String(10), nullable=False, unique=True)
    nombre = db.Column(db.String(40), nullable=False)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    def __str__(self):
        return self.codigo


class Subestacion(db.Model):
    __tablename__ = "subestacion"
    id_subestacion = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(20), nullable=False, unique=True)
    denominacion = db.Column(db.String(120), nullable=False)
    tipo_estructura = db.Column(db.String(30))  # Aérea, Caseta, Subterránea...
    potencia_kva = db.Column(db.Numeric(8, 2))
    alimentador = db.Column(db.String(40))
    nivel_tension = db.Column(db.String(30))
    direccion = db.Column(db.String(200))
    id_sector = db.Column(db.SmallInteger, db.ForeignKey("sector.id_sector"), nullable=False)
    latitud = db.Column(db.Numeric(9, 6))
    longitud = db.Column(db.Numeric(9, 6))
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    sector = db.relationship("Sector")

    def __str__(self):
        return f"{self.codigo} · {self.denominacion}"


class TipoTrabajo(db.Model):
    """[Extensión] Catálogo de tipos de trabajo. El ER guardaba el tipo como texto
    libre en la orden; se tipificó para filtrar y para evitar denominaciones no
    uniformes (hallazgo de la auditoría de la data histórica)."""
    __tablename__ = "tipo_trabajo"
    id_tipo_trabajo = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(100), nullable=False, unique=True)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    def __str__(self):
        return self.nombre


class OrdenMantenimiento(db.Model):
    __tablename__ = "orden_mantenimiento"
    id_om = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), nullable=False, unique=True)
    ticket_origen = db.Column(db.String(30))
    fecha_emision = db.Column(db.Date, nullable=False)
    fecha_programada = db.Column(db.Date, nullable=False)
    turno = db.Column(db.String(30))  # ventana horaria, p. ej. 08:00 - 13:00
    id_tipo_trabajo = db.Column(db.SmallInteger, db.ForeignKey("tipo_trabajo.id_tipo_trabajo"), nullable=False)
    id_subestacion = db.Column(db.Integer, db.ForeignKey("subestacion.id_subestacion"), nullable=False)
    id_cuadrilla = db.Column(db.SmallInteger, db.ForeignKey("cuadrilla.id_cuadrilla"))
    id_usuario_responsable = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"))
    protocolo = db.Column(db.String(60))
    indicaciones = db.Column(db.String(400))
    estado = db.Column(db.String(20), nullable=False, default="PROGRAMADA")

    tipo_trabajo = db.relationship("TipoTrabajo")
    subestacion = db.relationship("Subestacion")
    cuadrilla = db.relationship("Cuadrilla")
    responsable = db.relationship("Usuario")
    actividades = db.relationship("Actividad", back_populates="orden", order_by="Actividad.id_actividad")

    __table_args__ = (
        CheckConstraint("estado IN ('PROGRAMADA','ASIGNADA','EN_EJECUCION','EJECUTADA','ANULADA')",
                        name="ck_orden_estado"),
        CheckConstraint("fecha_programada >= fecha_emision", name="ck_orden_fechas"),
    )

    @property
    def actividad_vigente(self):
        """Última actividad de la orden (RN-09: cada actividad pertenece a una orden)."""
        return self.actividades[-1] if self.actividades else None

    def __str__(self):
        return self.numero


# ---------------------------------------------------------------------------
# 2. Actividad y sus registros
# ---------------------------------------------------------------------------
class Actividad(db.Model):
    __tablename__ = "actividad"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('BORRADOR','ENVIADO','OBSERVADO','APROBADO','CONSOLIDADO')",
            name="ck_actividad_estado"),
        CheckConstraint("fecha_fin IS NULL OR fecha_inicio IS NULL OR fecha_fin >= fecha_inicio",
                        name="ck_actividad_fechas"),
        Index("ix_actividad_estado", "estado"),
        {"comment": "Registro único de la actividad en el punto de ejecución (TO-BE)."},
    )
    id_actividad = db.Column(db.Integer, primary_key=True)
    id_om = db.Column(db.Integer, db.ForeignKey("orden_mantenimiento.id_om"), nullable=False)
    id_subestacion = db.Column(db.Integer, db.ForeignKey("subestacion.id_subestacion"), nullable=False)
    id_usuario_registra = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), nullable=False)
    id_expediente = db.Column(db.Integer, db.ForeignKey("expediente.id_expediente"))
    # Las fechas y la descripción se exigen al enviar (RV-02), no al crear el borrador.
    fecha_inicio = db.Column(db.DateTime)
    fecha_fin = db.Column(db.DateTime)
    descripcion = db.Column(db.String(400))
    observacion_tecnica = db.Column(db.String(400))
    latitud = db.Column(db.Numeric(9, 6))
    longitud = db.Column(db.Numeric(9, 6))
    precision_m = db.Column(db.Numeric(8, 1))
    estado = db.Column(db.String(25), nullable=False, default=EST_BORRADOR)
    fecha_registro = db.Column(db.DateTime, nullable=False, default=ahora, server_default=func.now())
    fecha_envio = db.Column(db.DateTime)
    fecha_aprobacion = db.Column(db.DateTime)
    id_usuario_aprueba = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"))

    orden = db.relationship("OrdenMantenimiento", back_populates="actividades")
    subestacion = db.relationship("Subestacion")
    registrador = db.relationship("Usuario", foreign_keys=[id_usuario_registra])
    aprobador = db.relationship("Usuario", foreign_keys=[id_usuario_aprueba])
    expediente = db.relationship("Expediente", back_populates="actividades")
    personal = db.relationship("ActividadPersonal", back_populates="actividad", cascade="all, delete-orphan")
    materiales = db.relationship("ActividadMaterial", back_populates="actividad", cascade="all, delete-orphan",
                                 order_by="ActividadMaterial.id_actividad_material")
    partidas = db.relationship("ActividadPartida", back_populates="actividad", cascade="all, delete-orphan",
                               order_by="ActividadPartida.id_actividad_partida")
    evidencias = db.relationship("Evidencia", back_populates="actividad", order_by="Evidencia.id_evidencia")
    documentos = db.relationship("DocumentoSeguridad", back_populates="actividad",
                                 order_by="DocumentoSeguridad.id_documento")
    mediciones = db.relationship("Medicion", back_populates="actividad", cascade="all, delete-orphan")
    observaciones = db.relationship("Observacion", back_populates="actividad",
                                    order_by="Observacion.fecha_recepcion.desc()")
    historial = db.relationship("HistorialEstado", back_populates="actividad",
                                order_by="HistorialEstado.fecha")

    @property
    def editable(self):
        """ES-01 y ES-03: solo en borrador u observado el técnico puede editar."""
        return self.estado in (EST_BORRADOR, EST_OBSERVADO)

    @property
    def importe_total(self):
        return sum((p.importe or Decimal("0")) for p in self.partidas)

    @property
    def observacion_pendiente(self):
        for o in self.observaciones:
            if o.estado == "PENDIENTE":
                return o
        return None

    @property
    def duracion_horas(self):
        if self.fecha_inicio and self.fecha_fin:
            return round((self.fecha_fin - self.fecha_inicio).total_seconds() / 3600, 2)
        return None

    @property
    def codigo(self):
        return f"ACT-{self.id_actividad:05d}"


class ActividadPersonal(db.Model):
    """Asociación actividad—usuario (N:M). Integra a la cuadrilla que participó
    y que figura en la charla de cinco minutos (RN-03)."""
    __tablename__ = "actividad_personal"
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad", ondelete="CASCADE"), primary_key=True)
    id_usuario = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), primary_key=True)
    funcion = db.Column(db.String(60))

    actividad = db.relationship("Actividad", back_populates="personal")
    usuario = db.relationship("Usuario")


class Material(db.Model):
    __tablename__ = "material"
    id_material = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(20), nullable=False, unique=True)
    denominacion = db.Column(db.String(150), nullable=False)
    denominacion_alterna = db.Column(
        db.String(300), comment="Variantes de denominación halladas en la auditoría (HC-01).")
    especificacion = db.Column(db.String(200))
    id_unidad = db.Column(db.SmallInteger, db.ForeignKey("unidad_medida.id_unidad"), nullable=False)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    unidad = db.relationship("UnidadMedida")

    def __str__(self):
        return f"{self.codigo} · {self.denominacion}"


class ActividadMaterial(db.Model):
    __tablename__ = "actividad_material"
    id_actividad_material = db.Column(db.Integer, primary_key=True)
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad", ondelete="CASCADE"), nullable=False)
    id_material = db.Column(db.Integer, db.ForeignKey("material.id_material"), nullable=False)
    cantidad = db.Column(db.Numeric(10, 2), nullable=False)
    es_retirado = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    actividad = db.relationship("Actividad", back_populates="materiales")
    material = db.relationship("Material")

    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_actmat_cantidad"),
        UniqueConstraint("id_actividad", "id_material", "es_retirado", name="uq_actmat"),
    )


class TipoEvidencia(db.Model):
    __tablename__ = "tipo_evidencia"
    id_tipo_evidencia = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    codigo = db.Column(db.String(10), unique=True)
    nombre = db.Column(db.String(60), nullable=False, unique=True)
    descripcion = db.Column(db.String(150))
    obligatoria = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    orden = db.Column(db.SmallInteger, nullable=False, default=0)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    def __str__(self):
        return self.nombre


class Evidencia(db.Model):
    __tablename__ = "evidencia"
    id_evidencia = db.Column(db.Integer, primary_key=True)
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad"), nullable=False)
    id_tipo_evidencia = db.Column(db.SmallInteger, db.ForeignKey("tipo_evidencia.id_tipo_evidencia"), nullable=False)
    id_usuario_captura = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), nullable=False)
    nombre_archivo = db.Column(db.String(150), nullable=False)
    ruta_archivo = db.Column(db.String(300), nullable=False)
    hash_archivo = db.Column(db.String(64), nullable=False, unique=True)
    tamano_bytes = db.Column(db.Integer)
    fecha_captura = db.Column(db.DateTime, nullable=False, default=ahora)
    fecha_carga = db.Column(db.DateTime, nullable=False, default=ahora, server_default=func.now())
    latitud = db.Column(db.Numeric(9, 6))
    longitud = db.Column(db.Numeric(9, 6))
    equipo_identificado = db.Column(db.String(100))

    actividad = db.relationship("Actividad", back_populates="evidencias")
    tipo = db.relationship("TipoEvidencia")
    usuario = db.relationship("Usuario")


class TipoDocumentoSeguridad(db.Model):
    __tablename__ = "tipo_documento_seguridad"
    id_tipo_doc = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(80), nullable=False, unique=True)
    norma_referencia = db.Column(db.String(120))
    obligatorio = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    orden = db.Column(db.SmallInteger, nullable=False, default=0)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    def __str__(self):
        return self.nombre


class DocumentoSeguridad(db.Model):
    __tablename__ = "documento_seguridad"
    id_documento = db.Column(db.Integer, primary_key=True)
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad"), nullable=False)
    id_tipo_doc = db.Column(db.SmallInteger, db.ForeignKey("tipo_documento_seguridad.id_tipo_doc"), nullable=False)
    id_usuario_registra = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), nullable=False)
    codigo_formato = db.Column(db.String(40), nullable=False)
    fecha_hora = db.Column(db.DateTime, nullable=False)
    nombre_archivo = db.Column(db.String(150))
    ruta_archivo = db.Column(db.String(300))
    fecha_registro = db.Column(db.DateTime, nullable=False, default=ahora, server_default=func.now())

    actividad = db.relationship("Actividad", back_populates="documentos")
    tipo = db.relationship("TipoDocumentoSeguridad")
    usuario = db.relationship("Usuario")

    __table_args__ = (UniqueConstraint("id_actividad", "id_tipo_doc", name="uq_doc_actividad_tipo"),)


class TipoMedicion(db.Model):
    """[Extensión] Parámetros eléctricos que se registran en el paso 2 (RN-04,
    RV-03). Los límites de tolerancia son parametrizables desde catálogos."""
    __tablename__ = "tipo_medicion"
    id_tipo_medicion = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(80), nullable=False, unique=True)
    id_unidad = db.Column(db.SmallInteger, db.ForeignKey("unidad_medida.id_unidad"), nullable=False)
    valor_min = db.Column(db.Numeric(10, 2))
    valor_max = db.Column(db.Numeric(10, 2))
    referencia = db.Column(db.String(120))
    obligatoria = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    orden = db.Column(db.SmallInteger, nullable=False, default=0)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    unidad = db.relationship("UnidadMedida")

    @property
    def rango_texto(self):
        u = self.unidad.codigo if self.unidad else ""

        def f(v):
            return f"{Decimal(v).normalize():f}"
        if self.valor_min is not None and self.valor_max is not None:
            return f"{f(self.valor_min)} – {f(self.valor_max)} {u}"
        if self.valor_max is not None:
            return f"≤ {f(self.valor_max)} {u}"
        if self.valor_min is not None:
            return f"≥ {f(self.valor_min)} {u}"
        return "—"

    def __str__(self):
        return self.nombre


class Medicion(db.Model):
    """[Extensión] Valor medido por actividad y parámetro."""
    __tablename__ = "medicion"
    id_medicion = db.Column(db.Integer, primary_key=True)
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad", ondelete="CASCADE"), nullable=False)
    id_tipo_medicion = db.Column(db.SmallInteger, db.ForeignKey("tipo_medicion.id_tipo_medicion"), nullable=False)
    valor = db.Column(db.Numeric(10, 2), nullable=False)

    actividad = db.relationship("Actividad", back_populates="mediciones")
    tipo = db.relationship("TipoMedicion")

    __table_args__ = (UniqueConstraint("id_actividad", "id_tipo_medicion", name="uq_medicion"),)

    @property
    def conforme(self):
        t = self.tipo
        if t.valor_min is not None and self.valor < t.valor_min:
            return False
        if t.valor_max is not None and self.valor > t.valor_max:
            return False
        return True


# ---------------------------------------------------------------------------
# 3. Valorización, expediente y observaciones
# ---------------------------------------------------------------------------
class Partida(db.Model):
    __tablename__ = "partida"
    id_partida = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(20), nullable=False)
    descripcion = db.Column(db.String(200), nullable=False)
    id_unidad = db.Column(db.SmallInteger, db.ForeignKey("unidad_medida.id_unidad"), nullable=False)
    precio_unitario = db.Column(db.Numeric(12, 2), nullable=False)
    fecha_vigencia_inicio = db.Column(db.Date, nullable=False)
    fecha_vigencia_fin = db.Column(db.Date)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    unidad = db.relationship("UnidadMedida")

    __table_args__ = (
        UniqueConstraint("codigo", "fecha_vigencia_inicio", name="uq_partida_codigo_vigencia"),
        CheckConstraint("precio_unitario >= 0", name="ck_partida_precio"),
    )

    def __str__(self):
        return f"{self.codigo} {self.descripcion}"


class ActividadPartida(db.Model):
    __tablename__ = "actividad_partida"
    id_actividad_partida = db.Column(db.Integer, primary_key=True)
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad", ondelete="CASCADE"), nullable=False)
    id_partida = db.Column(db.Integer, db.ForeignKey("partida.id_partida"), nullable=False)
    metrado = db.Column(db.Numeric(10, 2), nullable=False)
    precio_unitario_aplicado = db.Column(db.Numeric(12, 2), nullable=False)
    importe = db.Column(db.Numeric(14, 2), nullable=False)

    actividad = db.relationship("Actividad", back_populates="partidas")
    partida = db.relationship("Partida")

    __table_args__ = (CheckConstraint("metrado > 0", name="ck_actpar_metrado"),)


class Expediente(db.Model):
    __tablename__ = "expediente"
    id_expediente = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(30), nullable=False, unique=True)
    periodo = db.Column(db.String(7), nullable=False)  # AAAA-MM
    id_usuario_genera = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), nullable=False)
    id_usuario_aprueba = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"))
    fecha_generacion = db.Column(db.DateTime, nullable=False, default=ahora)
    fecha_remision = db.Column(db.DateTime)
    importe_total = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    estado = db.Column(db.String(20), nullable=False, default="GENERADO")

    generador = db.relationship("Usuario", foreign_keys=[id_usuario_genera])
    aprobador = db.relationship("Usuario", foreign_keys=[id_usuario_aprueba])
    actividades = db.relationship("Actividad", back_populates="expediente", order_by="Actividad.id_actividad")
    observaciones = db.relationship("Observacion", back_populates="expediente",
                                    order_by="Observacion.fecha_recepcion")

    __table_args__ = (
        CheckConstraint("estado IN ('GENERADO','REMITIDO','OBSERVADO','CONFORME')", name="ck_expediente_estado"),
        CheckConstraint("periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="ck_expediente_periodo"),
    )

    def recalcular_importe(self):
        self.importe_total = sum((a.importe_total for a in self.actividades), Decimal("0"))


class TipoObservacion(db.Model):
    __tablename__ = "tipo_observacion"
    id_tipo_observacion = db.Column(db.SmallInteger, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(100), nullable=False, unique=True)
    estado = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())

    def __str__(self):
        return self.nombre


class Observacion(db.Model):
    """Observación o devolución. Puede venir del cliente sobre un expediente
    (ámbito CLIENTE) o del supervisor sobre una actividad (ámbito INTERNA).
    [Extensión] se añadió ``id_actividad`` y ``ambito`` para las internas."""
    __tablename__ = "observacion"
    id_observacion = db.Column(db.Integer, primary_key=True)
    id_expediente = db.Column(db.Integer, db.ForeignKey("expediente.id_expediente"))
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad"))
    id_tipo_observacion = db.Column(db.SmallInteger, db.ForeignKey("tipo_observacion.id_tipo_observacion"),
                                    nullable=False)
    id_usuario_atiende = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), nullable=False)
    ambito = db.Column(db.String(10), nullable=False, default="INTERNA")
    descripcion = db.Column(db.String(400), nullable=False)
    fecha_recepcion = db.Column(db.DateTime, nullable=False, default=ahora)
    fecha_subsanacion = db.Column(db.DateTime)
    estado = db.Column(db.String(12), nullable=False, default="PENDIENTE")

    expediente = db.relationship("Expediente", back_populates="observaciones")
    actividad = db.relationship("Actividad", back_populates="observaciones")
    tipo = db.relationship("TipoObservacion")
    usuario = db.relationship("Usuario")

    __table_args__ = (
        CheckConstraint("id_expediente IS NOT NULL OR id_actividad IS NOT NULL", name="ck_obs_origen"),
        CheckConstraint("ambito IN ('INTERNA','CLIENTE')", name="ck_obs_ambito"),
        CheckConstraint("estado IN ('PENDIENTE','SUBSANADA')", name="ck_obs_estado"),
    )


# ---------------------------------------------------------------------------
# 4. Trazabilidad
# ---------------------------------------------------------------------------
class HistorialEstado(db.Model):
    """[Extensión] Historial de estados de la actividad (Actividad 18): quién
    produjo cada transición y cuándo."""
    __tablename__ = "historial_estado"
    id_historial = db.Column(db.Integer, primary_key=True)
    id_actividad = db.Column(db.Integer, db.ForeignKey("actividad.id_actividad"), nullable=False)
    estado_anterior = db.Column(db.String(25))
    estado_nuevo = db.Column(db.String(25), nullable=False)
    id_usuario = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"), nullable=False)
    fecha = db.Column(db.DateTime, nullable=False, default=ahora)
    comentario = db.Column(db.String(400))

    actividad = db.relationship("Actividad", back_populates="historial")
    usuario = db.relationship("Usuario")


class Bitacora(db.Model):
    """Bitácora de operaciones (RNF-10). Se llena automáticamente; ver audit.py."""
    __tablename__ = "bitacora"
    id_bitacora = db.Column(db.BigInteger, primary_key=True)
    id_usuario = db.Column(db.Integer, db.ForeignKey("usuario.id_usuario"))
    modulo = db.Column(db.String(40))
    tabla_afectada = db.Column(db.String(40), nullable=False)
    id_registro = db.Column(db.String(40))
    operacion = db.Column(db.String(10), nullable=False)
    fecha = db.Column(db.DateTime, nullable=False, default=ahora, server_default=func.now())
    ip = db.Column(db.String(45))
    detalle = db.Column(db.Text)

    usuario = db.relationship("Usuario")

    __table_args__ = (
        CheckConstraint("operacion IN ('INSERT','UPDATE','DELETE','LOGIN','LOGOUT','EXPORT')",
                        name="ck_bitacora_operacion"),
        Index("ix_bitacora_fecha", "fecha"),
    )
