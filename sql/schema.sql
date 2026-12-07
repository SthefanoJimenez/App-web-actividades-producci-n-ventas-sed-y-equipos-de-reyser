-- Esquema generado desde app/models.py (PostgreSQL 16 / Neon)
-- Ejecutable con: psql "$DATABASE_URL" -f sql/schema.sql

CREATE TABLE cuadrilla (
	id_cuadrilla SMALLSERIAL NOT NULL, 
	codigo VARCHAR(10) NOT NULL, 
	nombre VARCHAR(60), 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_cuadrilla), 
	UNIQUE (codigo)
);

CREATE TABLE rol (
	id_rol SMALLSERIAL NOT NULL, 
	nombre VARCHAR(40) NOT NULL, 
	etiqueta VARCHAR(60) NOT NULL, 
	descripcion VARCHAR(150), 
	PRIMARY KEY (id_rol), 
	UNIQUE (nombre)
);

CREATE TABLE sector (
	id_sector SMALLSERIAL NOT NULL, 
	nombre VARCHAR(60) NOT NULL, 
	descripcion VARCHAR(150), 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_sector), 
	UNIQUE (nombre)
);

CREATE TABLE tipo_documento_seguridad (
	id_tipo_doc SMALLSERIAL NOT NULL, 
	nombre VARCHAR(80) NOT NULL, 
	norma_referencia VARCHAR(120), 
	obligatorio BOOLEAN DEFAULT true NOT NULL, 
	orden SMALLINT NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_tipo_doc), 
	UNIQUE (nombre)
);

CREATE TABLE tipo_evidencia (
	id_tipo_evidencia SMALLSERIAL NOT NULL, 
	codigo VARCHAR(10), 
	nombre VARCHAR(60) NOT NULL, 
	descripcion VARCHAR(150), 
	obligatoria BOOLEAN DEFAULT false NOT NULL, 
	orden SMALLINT NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_tipo_evidencia), 
	UNIQUE (codigo), 
	UNIQUE (nombre)
);

CREATE TABLE tipo_observacion (
	id_tipo_observacion SMALLSERIAL NOT NULL, 
	nombre VARCHAR(100) NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_tipo_observacion), 
	UNIQUE (nombre)
);

CREATE TABLE tipo_trabajo (
	id_tipo_trabajo SMALLSERIAL NOT NULL, 
	nombre VARCHAR(100) NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_tipo_trabajo), 
	UNIQUE (nombre)
);

CREATE TABLE unidad_medida (
	id_unidad SMALLSERIAL NOT NULL, 
	codigo VARCHAR(10) NOT NULL, 
	nombre VARCHAR(40) NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_unidad), 
	UNIQUE (codigo)
);

CREATE TABLE material (
	id_material SERIAL NOT NULL, 
	codigo VARCHAR(20) NOT NULL, 
	denominacion VARCHAR(150) NOT NULL, 
	denominacion_alterna VARCHAR(300), 
	especificacion VARCHAR(200), 
	id_unidad SMALLINT NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_material), 
	UNIQUE (codigo), 
	FOREIGN KEY(id_unidad) REFERENCES unidad_medida (id_unidad)
);

CREATE TABLE partida (
	id_partida SERIAL NOT NULL, 
	codigo VARCHAR(20) NOT NULL, 
	descripcion VARCHAR(200) NOT NULL, 
	id_unidad SMALLINT NOT NULL, 
	precio_unitario NUMERIC(12, 2) NOT NULL, 
	fecha_vigencia_inicio DATE NOT NULL, 
	fecha_vigencia_fin DATE, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_partida), 
	CONSTRAINT uq_partida_codigo_vigencia UNIQUE (codigo, fecha_vigencia_inicio), 
	CONSTRAINT ck_partida_precio CHECK (precio_unitario >= 0), 
	FOREIGN KEY(id_unidad) REFERENCES unidad_medida (id_unidad)
);

CREATE TABLE subestacion (
	id_subestacion SERIAL NOT NULL, 
	codigo VARCHAR(20) NOT NULL, 
	denominacion VARCHAR(120) NOT NULL, 
	tipo_estructura VARCHAR(30), 
	potencia_kva NUMERIC(8, 2), 
	alimentador VARCHAR(40), 
	nivel_tension VARCHAR(30), 
	direccion VARCHAR(200), 
	id_sector SMALLINT NOT NULL, 
	latitud NUMERIC(9, 6), 
	longitud NUMERIC(9, 6), 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_subestacion), 
	UNIQUE (codigo), 
	FOREIGN KEY(id_sector) REFERENCES sector (id_sector)
);

CREATE TABLE tipo_medicion (
	id_tipo_medicion SMALLSERIAL NOT NULL, 
	nombre VARCHAR(80) NOT NULL, 
	id_unidad SMALLINT NOT NULL, 
	valor_min NUMERIC(10, 2), 
	valor_max NUMERIC(10, 2), 
	referencia VARCHAR(120), 
	obligatoria BOOLEAN DEFAULT true NOT NULL, 
	orden SMALLINT NOT NULL, 
	estado BOOLEAN DEFAULT true NOT NULL, 
	PRIMARY KEY (id_tipo_medicion), 
	UNIQUE (nombre), 
	FOREIGN KEY(id_unidad) REFERENCES unidad_medida (id_unidad)
);

CREATE TABLE usuario (
	id_usuario SERIAL NOT NULL, 
	id_rol SMALLINT NOT NULL, 
	id_cuadrilla SMALLINT, 
	nombres VARCHAR(80) NOT NULL, 
	apellidos VARCHAR(80) NOT NULL, 
	dni VARCHAR(8) NOT NULL, 
	correo VARCHAR(120), 
	usuario VARCHAR(40) NOT NULL, 
	contrasena_hash VARCHAR(255) NOT NULL, 
	cargo VARCHAR(60), 
	matricula VARCHAR(20), 
	estado BOOLEAN DEFAULT true NOT NULL, 
	ultimo_acceso TIMESTAMP WITHOUT TIME ZONE, 
	fecha_registro TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id_usuario), 
	CONSTRAINT ck_usuario_dni CHECK (dni ~ '^[0-9]{8}$'), 
	FOREIGN KEY(id_rol) REFERENCES rol (id_rol), 
	FOREIGN KEY(id_cuadrilla) REFERENCES cuadrilla (id_cuadrilla), 
	UNIQUE (dni), 
	UNIQUE (correo), 
	UNIQUE (usuario)
);

CREATE TABLE bitacora (
	id_bitacora BIGSERIAL NOT NULL, 
	id_usuario INTEGER, 
	modulo VARCHAR(40), 
	tabla_afectada VARCHAR(40) NOT NULL, 
	id_registro VARCHAR(40), 
	operacion VARCHAR(10) NOT NULL, 
	fecha TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	ip VARCHAR(45), 
	detalle TEXT, 
	PRIMARY KEY (id_bitacora), 
	CONSTRAINT ck_bitacora_operacion CHECK (operacion IN ('INSERT','UPDATE','DELETE','LOGIN','LOGOUT','EXPORT')), 
	FOREIGN KEY(id_usuario) REFERENCES usuario (id_usuario)
);

CREATE INDEX ix_bitacora_fecha ON bitacora (fecha);

CREATE TABLE expediente (
	id_expediente SERIAL NOT NULL, 
	codigo VARCHAR(30) NOT NULL, 
	periodo VARCHAR(7) NOT NULL, 
	id_usuario_genera INTEGER NOT NULL, 
	id_usuario_aprueba INTEGER, 
	fecha_generacion TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	fecha_remision TIMESTAMP WITHOUT TIME ZONE, 
	importe_total NUMERIC(14, 2) NOT NULL, 
	estado VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id_expediente), 
	CONSTRAINT ck_expediente_estado CHECK (estado IN ('GENERADO','REMITIDO','OBSERVADO','CONFORME')), 
	CONSTRAINT ck_expediente_periodo CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'), 
	UNIQUE (codigo), 
	FOREIGN KEY(id_usuario_genera) REFERENCES usuario (id_usuario), 
	FOREIGN KEY(id_usuario_aprueba) REFERENCES usuario (id_usuario)
);

CREATE TABLE orden_mantenimiento (
	id_om SERIAL NOT NULL, 
	numero VARCHAR(20) NOT NULL, 
	ticket_origen VARCHAR(30), 
	fecha_emision DATE NOT NULL, 
	fecha_programada DATE NOT NULL, 
	turno VARCHAR(30), 
	id_tipo_trabajo SMALLINT NOT NULL, 
	id_subestacion INTEGER NOT NULL, 
	id_cuadrilla SMALLINT, 
	id_usuario_responsable INTEGER, 
	protocolo VARCHAR(60), 
	indicaciones VARCHAR(400), 
	estado VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id_om), 
	CONSTRAINT ck_orden_estado CHECK (estado IN ('PROGRAMADA','ASIGNADA','EN_EJECUCION','EJECUTADA','ANULADA')), 
	CONSTRAINT ck_orden_fechas CHECK (fecha_programada >= fecha_emision), 
	UNIQUE (numero), 
	FOREIGN KEY(id_tipo_trabajo) REFERENCES tipo_trabajo (id_tipo_trabajo), 
	FOREIGN KEY(id_subestacion) REFERENCES subestacion (id_subestacion), 
	FOREIGN KEY(id_cuadrilla) REFERENCES cuadrilla (id_cuadrilla), 
	FOREIGN KEY(id_usuario_responsable) REFERENCES usuario (id_usuario)
);

CREATE TABLE actividad (
	id_actividad SERIAL NOT NULL, 
	id_om INTEGER NOT NULL, 
	id_subestacion INTEGER NOT NULL, 
	id_usuario_registra INTEGER NOT NULL, 
	id_expediente INTEGER, 
	fecha_inicio TIMESTAMP WITHOUT TIME ZONE, 
	fecha_fin TIMESTAMP WITHOUT TIME ZONE, 
	descripcion VARCHAR(400), 
	observacion_tecnica VARCHAR(400), 
	latitud NUMERIC(9, 6), 
	longitud NUMERIC(9, 6), 
	precision_m NUMERIC(8, 1), 
	estado VARCHAR(25) NOT NULL, 
	fecha_registro TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	fecha_envio TIMESTAMP WITHOUT TIME ZONE, 
	fecha_aprobacion TIMESTAMP WITHOUT TIME ZONE, 
	id_usuario_aprueba INTEGER, 
	PRIMARY KEY (id_actividad), 
	CONSTRAINT ck_actividad_estado CHECK (estado IN ('BORRADOR','ENVIADO','OBSERVADO','APROBADO','CONSOLIDADO')), 
	CONSTRAINT ck_actividad_fechas CHECK (fecha_fin IS NULL OR fecha_inicio IS NULL OR fecha_fin >= fecha_inicio), 
	FOREIGN KEY(id_om) REFERENCES orden_mantenimiento (id_om), 
	FOREIGN KEY(id_subestacion) REFERENCES subestacion (id_subestacion), 
	FOREIGN KEY(id_usuario_registra) REFERENCES usuario (id_usuario), 
	FOREIGN KEY(id_expediente) REFERENCES expediente (id_expediente), 
	FOREIGN KEY(id_usuario_aprueba) REFERENCES usuario (id_usuario)
);

CREATE INDEX ix_actividad_estado ON actividad (estado);

CREATE TABLE actividad_material (
	id_actividad_material SERIAL NOT NULL, 
	id_actividad INTEGER NOT NULL, 
	id_material INTEGER NOT NULL, 
	cantidad NUMERIC(10, 2) NOT NULL, 
	es_retirado BOOLEAN DEFAULT false NOT NULL, 
	PRIMARY KEY (id_actividad_material), 
	CONSTRAINT ck_actmat_cantidad CHECK (cantidad > 0), 
	CONSTRAINT uq_actmat UNIQUE (id_actividad, id_material, es_retirado), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad) ON DELETE CASCADE, 
	FOREIGN KEY(id_material) REFERENCES material (id_material)
);

CREATE TABLE actividad_partida (
	id_actividad_partida SERIAL NOT NULL, 
	id_actividad INTEGER NOT NULL, 
	id_partida INTEGER NOT NULL, 
	metrado NUMERIC(10, 2) NOT NULL, 
	precio_unitario_aplicado NUMERIC(12, 2) NOT NULL, 
	importe NUMERIC(14, 2) NOT NULL, 
	PRIMARY KEY (id_actividad_partida), 
	CONSTRAINT ck_actpar_metrado CHECK (metrado > 0), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad) ON DELETE CASCADE, 
	FOREIGN KEY(id_partida) REFERENCES partida (id_partida)
);

CREATE TABLE actividad_personal (
	id_actividad INTEGER NOT NULL, 
	id_usuario INTEGER NOT NULL, 
	funcion VARCHAR(60), 
	PRIMARY KEY (id_actividad, id_usuario), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad) ON DELETE CASCADE, 
	FOREIGN KEY(id_usuario) REFERENCES usuario (id_usuario)
);

CREATE TABLE documento_seguridad (
	id_documento SERIAL NOT NULL, 
	id_actividad INTEGER NOT NULL, 
	id_tipo_doc SMALLINT NOT NULL, 
	id_usuario_registra INTEGER NOT NULL, 
	codigo_formato VARCHAR(40) NOT NULL, 
	fecha_hora TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	nombre_archivo VARCHAR(150), 
	ruta_archivo VARCHAR(300), 
	fecha_registro TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id_documento), 
	CONSTRAINT uq_doc_actividad_tipo UNIQUE (id_actividad, id_tipo_doc), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad), 
	FOREIGN KEY(id_tipo_doc) REFERENCES tipo_documento_seguridad (id_tipo_doc), 
	FOREIGN KEY(id_usuario_registra) REFERENCES usuario (id_usuario)
);

CREATE TABLE evidencia (
	id_evidencia SERIAL NOT NULL, 
	id_actividad INTEGER NOT NULL, 
	id_tipo_evidencia SMALLINT NOT NULL, 
	id_usuario_captura INTEGER NOT NULL, 
	nombre_archivo VARCHAR(150) NOT NULL, 
	ruta_archivo VARCHAR(300) NOT NULL, 
	hash_archivo VARCHAR(64) NOT NULL, 
	tamano_bytes INTEGER, 
	fecha_captura TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	fecha_carga TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	latitud NUMERIC(9, 6), 
	longitud NUMERIC(9, 6), 
	equipo_identificado VARCHAR(100), 
	PRIMARY KEY (id_evidencia), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad), 
	FOREIGN KEY(id_tipo_evidencia) REFERENCES tipo_evidencia (id_tipo_evidencia), 
	FOREIGN KEY(id_usuario_captura) REFERENCES usuario (id_usuario), 
	UNIQUE (hash_archivo)
);

CREATE TABLE historial_estado (
	id_historial SERIAL NOT NULL, 
	id_actividad INTEGER NOT NULL, 
	estado_anterior VARCHAR(25), 
	estado_nuevo VARCHAR(25) NOT NULL, 
	id_usuario INTEGER NOT NULL, 
	fecha TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	comentario VARCHAR(400), 
	PRIMARY KEY (id_historial), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad), 
	FOREIGN KEY(id_usuario) REFERENCES usuario (id_usuario)
);

CREATE TABLE medicion (
	id_medicion SERIAL NOT NULL, 
	id_actividad INTEGER NOT NULL, 
	id_tipo_medicion SMALLINT NOT NULL, 
	valor NUMERIC(10, 2) NOT NULL, 
	PRIMARY KEY (id_medicion), 
	CONSTRAINT uq_medicion UNIQUE (id_actividad, id_tipo_medicion), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad) ON DELETE CASCADE, 
	FOREIGN KEY(id_tipo_medicion) REFERENCES tipo_medicion (id_tipo_medicion)
);

CREATE TABLE observacion (
	id_observacion SERIAL NOT NULL, 
	id_expediente INTEGER, 
	id_actividad INTEGER, 
	id_tipo_observacion SMALLINT NOT NULL, 
	id_usuario_atiende INTEGER NOT NULL, 
	ambito VARCHAR(10) NOT NULL, 
	descripcion VARCHAR(400) NOT NULL, 
	fecha_recepcion TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	fecha_subsanacion TIMESTAMP WITHOUT TIME ZONE, 
	estado VARCHAR(12) NOT NULL, 
	PRIMARY KEY (id_observacion), 
	CONSTRAINT ck_obs_origen CHECK (id_expediente IS NOT NULL OR id_actividad IS NOT NULL), 
	CONSTRAINT ck_obs_ambito CHECK (ambito IN ('INTERNA','CLIENTE')), 
	CONSTRAINT ck_obs_estado CHECK (estado IN ('PENDIENTE','SUBSANADA')), 
	FOREIGN KEY(id_expediente) REFERENCES expediente (id_expediente), 
	FOREIGN KEY(id_actividad) REFERENCES actividad (id_actividad), 
	FOREIGN KEY(id_tipo_observacion) REFERENCES tipo_observacion (id_tipo_observacion), 
	FOREIGN KEY(id_usuario_atiende) REFERENCES usuario (id_usuario)
);
