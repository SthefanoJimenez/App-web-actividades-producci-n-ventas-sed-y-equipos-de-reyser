"""Comandos de administración:

    flask init-db        Crea las tablas en la base de datos (Neon).
    flask seed-base      Carga los catálogos que define el informe (perfiles,
                         tipos de evidencia, documentos de seguridad, etc.).
    flask create-admin   Crea la cuenta del administrador.
    flask seed-demo      Carga datos de DEMOSTRACIÓN (ficticios) para probar.
    flask export-schema  Regenera sql/schema.sql a partir de los modelos.
    flask check-db       Muestra a qué base está conectada la app.
    flask listar-usuarios
    flask cambiar-clave USUARIO
"""
import getpass
import io
import os
import random
from datetime import date, datetime, timedelta
from decimal import Decimal

import click
from PIL import Image, ImageDraw
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from .extensions import db
from .models import (EST_APROBADO, EST_BORRADOR, EST_CONSOLIDADO, EST_ENVIADO, EST_OBSERVADO,
                     Actividad, ActividadMaterial, ActividadPartida, ActividadPersonal, Cuadrilla,
                     DocumentoSeguridad, Evidencia, Expediente, HistorialEstado, Material, Medicion,
                     Observacion, OrdenMantenimiento, Partida, Rol, Sector, Subestacion,
                     TipoDocumentoSeguridad, TipoEvidencia, TipoMedicion, TipoObservacion,
                     TipoTrabajo, UnidadMedida, Usuario)

ROLES = [
    ("ADMINISTRADOR", "Administrador", "Gestiona usuarios, catálogos y bitácora."),
    ("JEFE_AREA", "Jefe de área", "Programa órdenes, revisa registros, valoriza y consulta indicadores."),
    ("TECNICO_CAMPO", "Técnico de campo", "Registra la actividad ejecutada y sus evidencias."),
    ("OFICINA_TECNICA", "Oficina técnica", "Mantiene catálogos, valoriza, consolida y exporta."),
    ("CONSULTA", "Consulta", "Consulta actividades, evidencias e indicadores."),
]

# Tabla 26 del informe
TIPOS_EVIDENCIA = [
    ("TE-01", "Antes del trabajo", "Estado en que se encontró la subestación o el equipo al llegar.", True),
    ("TE-02", "Durante el trabajo", "Trabajo efectivamente realizado por la cuadrilla.", True),
    ("TE-03", "Después del trabajo", "Estado en que quedó la subestación o el equipo.", True),
    ("TE-04", "Placa o código de la SED", "Identificación del equipo y su correspondencia con la orden.", True),
    ("TE-05", "Material instalado o retirado", "Correspondencia entre el material declarado y el instalado.", False),
    ("TE-06", "Medición o parámetro", "Lectura registrada en el formulario de datos técnicos.", False),
]

TIPOS_DOC = [
    ("Charla de 5 minutos", "Formato de charla de seguridad previa al trabajo"),
    ("PETAR", "Permiso escrito para trabajos de alto riesgo"),
    ("Permiso de trabajo", "Autorización del trabajo emitida para la orden"),
]

UNIDADES = [("UND", "Unidad"), ("M", "Metro"), ("KG", "Kilogramo"), ("JGO", "Juego"),
            ("GLB", "Global"), ("L", "Litro"), ("SED", "Subestación"), ("PTO", "Punto"),
            ("V", "Voltio"), ("A", "Amperio"), ("OHM", "Ohmio"), ("°C", "Grado Celsius")]

# Parámetros de la pantalla de mediciones (Figuras 11 y 12 de los mockups).
# Los rangos son valores de referencia del prototipo; revíselos con la norma vigente.
TIPOS_MEDICION = [
    ("Tensión fase R (BT)", "V", 209, 231, "220 V ± 5 %", True),
    ("Tensión fase S (BT)", "V", 209, 231, "220 V ± 5 %", True),
    ("Tensión fase T (BT)", "V", 209, 231, "220 V ± 5 %", True),
    ("Corriente de carga máxima", "A", None, None, "Según potencia nominal", True),
    ("Resistencia de puesta a tierra", "OHM", None, 25, "Límite admisible < 25 Ω", True),
    ("Temperatura del transformador", "°C", None, 65, "Límite < 65 °C", True),
]

TIPOS_OBSERVACION = [
    "Evidencia fotográfica incompleta", "Evidencia fotográfica ilegible o no corresponde",
    "Documentación de seguridad incompleta", "Medición faltante o fuera de rango",
    "Material no corresponde al catálogo", "Datos de la orden no coinciden",
    "Partida o metrado incorrecto", "Formato del informe del cliente",
]

TIPOS_TRABAJO = [
    "Mantenimiento preventivo de SED", "Mantenimiento correctivo de SED",
    "Termografía y balance de fases", "Muestreo y rigidez dieléctrica de aceite",
    "Mejoramiento de puesta a tierra", "Cambio de fusibles y seccionadores",
    "Inspección estructural", "Reubicación de transformador",
]


def _get_or_create(model, defaults=None, **kw):
    obj = model.query.filter_by(**kw).first()
    if obj:
        return obj, False
    obj = model(**kw, **(defaults or {}))
    db.session.add(obj)
    return obj, True


def cargar_base():
    for nombre, etiqueta, desc in ROLES:
        _get_or_create(Rol, {"etiqueta": etiqueta, "descripcion": desc}, nombre=nombre)
    for i, (cod, nom, desc, obl) in enumerate(TIPOS_EVIDENCIA, 1):
        _get_or_create(TipoEvidencia, {"codigo": cod, "descripcion": desc, "obligatoria": obl, "orden": i}, nombre=nom)
    for i, (nom, norma) in enumerate(TIPOS_DOC, 1):
        _get_or_create(TipoDocumentoSeguridad, {"norma_referencia": norma, "obligatorio": True, "orden": i}, nombre=nom)
    for cod, nom in UNIDADES:
        _get_or_create(UnidadMedida, {"nombre": nom}, codigo=cod)
    db.session.flush()
    unidades = {u.codigo: u for u in UnidadMedida.query.all()}
    for i, (nom, u, vmin, vmax, ref, obl) in enumerate(TIPOS_MEDICION, 1):
        _get_or_create(TipoMedicion, {"id_unidad": unidades[u].id_unidad, "valor_min": vmin, "valor_max": vmax,
                                      "referencia": ref, "obligatoria": obl, "orden": i}, nombre=nom)
    for nom in TIPOS_OBSERVACION:
        _get_or_create(TipoObservacion, nombre=nom)
    for nom in TIPOS_TRABAJO:
        _get_or_create(TipoTrabajo, nombre=nom)
    db.session.commit()


# ---------------------------------------------------------------------------
# Datos de demostración
# ---------------------------------------------------------------------------
def _foto_demo(texto, color):
    img = Image.new("RGB", (960, 720), color)
    d = ImageDraw.Draw(img)
    d.rectangle([30, 30, 930, 690], outline=(255, 255, 255), width=4)
    d.text((60, 60), "FOTO DE DEMOSTRACIÓN", fill=(255, 255, 255))
    d.text((60, 100), texto, fill=(255, 255, 255))
    d.text((60, 140), datetime.now().isoformat(timespec="seconds"), fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


PDF_DEMO = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>"
            b"endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF")


def _guardar_bytes(app, relativa, datos):
    destino = os.path.join(app.config["UPLOAD_FOLDER"], relativa)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "wb") as fh:
        fh.write(datos)


def _completar_actividad(app, act, cuadrilla, tecnico, inicio, rnd, fotos=True):
    import hashlib
    act.fecha_inicio = inicio
    act.fecha_fin = inicio + timedelta(hours=rnd.choice([3, 4, 5]), minutes=rnd.choice([0, 15, 30, 45]))
    act.descripcion = (f"{act.orden.tipo_trabajo.nombre}: limpieza de aisladores, ajuste de conexiones "
                       "y verificación de parámetros eléctricos. (Registro de demostración)")
    for i, u in enumerate(cuadrilla.integrantes_activos):
        act.personal.append(ActividadPersonal(id_usuario=u.id_usuario,
                                              funcion="Líder / Liniero" if i == 0 else "Técnico electricista"))
    for t in TipoDocumentoSeguridad.query.all():
        rel = f"documentos/{act.id_actividad}/demo_{t.id_tipo_doc}.pdf"
        _guardar_bytes(app, rel, PDF_DEMO)
        db.session.add(DocumentoSeguridad(actividad=act, id_tipo_doc=t.id_tipo_doc,
                                          id_usuario_registra=tecnico.id_usuario,
                                          codigo_formato=f"FOR-SST-{rnd.randint(100, 999)}",
                                          fecha_hora=inicio - timedelta(minutes=20),
                                          nombre_archivo=f"{t.nombre}.pdf", ruta_archivo=rel))
    valores = {"V": lambda: rnd.uniform(214, 229), "A": lambda: rnd.uniform(80, 300),
               "OHM": lambda: rnd.uniform(6, 22), "°C": lambda: rnd.uniform(38, 62)}
    for tm in TipoMedicion.query.all():
        act.mediciones.append(Medicion(id_tipo_medicion=tm.id_tipo_medicion,
                                       valor=Decimal(f"{valores[tm.unidad.codigo]():.1f}")))
    mats = Material.query.order_by(Material.id_material).all()
    for m in rnd.sample(mats, 2):
        act.materiales.append(ActividadMaterial(id_material=m.id_material,
                                                cantidad=Decimal(rnd.choice([1, 2, 3, 6])), es_retirado=False))
    if fotos:
        colores = [(40, 70, 110), (60, 100, 80), (110, 80, 50), (80, 60, 110)]
        for i, te in enumerate(TipoEvidencia.query.filter_by(obligatoria=True).order_by(TipoEvidencia.orden)):
            datos = _foto_demo(f"{act.subestacion.codigo} · {te.nombre}", colores[i % 4])
            digest = hashlib.sha256(datos + str(act.id_actividad).encode() + te.nombre.encode()).hexdigest()
            rel = f"evidencias/{act.id_actividad}/{digest[:16]}.jpg"
            _guardar_bytes(app, rel, datos)
            db.session.add(Evidencia(actividad=act, id_tipo_evidencia=te.id_tipo_evidencia,
                                     id_usuario_captura=tecnico.id_usuario, nombre_archivo=f"{te.codigo}.jpg",
                                     ruta_archivo=rel, hash_archivo=digest, tamano_bytes=len(datos),
                                     fecha_captura=inicio + timedelta(minutes=30 * i),
                                     latitud=act.subestacion.latitud, longitud=act.subestacion.longitud,
                                     equipo_identificado=act.subestacion.codigo))


def cargar_demo(app):
    rnd = random.Random(42)
    cargar_base()
    roles = {r.nombre: r for r in Rol.query.all()}
    und = {u.codigo: u for u in UnidadMedida.query.all()}

    sectores = {}
    for nom in ["Trujillo Norte", "Trujillo Centro", "La Esperanza", "Víctor Larco"]:
        sectores[nom], _ = _get_or_create(Sector, nombre=nom)
    cuadrillas = {}
    for cod in ["C-01", "C-02", "C-03"]:
        cuadrillas[cod], _ = _get_or_create(Cuadrilla, {"nombre": f"Cuadrilla {cod}"}, codigo=cod)
    db.session.flush()

    usuarios = [
        ("admin", "Ana", "Torres Ríos", "40000001", "ADMINISTRADOR", None, "Administradora del sistema"),
        ("jefe", "Carlos", "Mendoza Ruiz", "40000002", "JEFE_AREA", None, "Jefe de área SED y Equipos"),
        ("oficina", "Lucía", "Paredes Gil", "40000003", "OFICINA_TECNICA", None, "Asistente de oficina técnica"),
        ("consulta", "Mario", "Castro León", "40000004", "CONSULTA", None, "Consulta"),
        ("tecnico1", "Jhon", "Vargas Castillo", "40000011", "TECNICO_CAMPO", "C-02", "Técnico de campo"),
        ("tecnico2", "Raúl", "Zavaleta Cruz", "40000012", "TECNICO_CAMPO", "C-02", "Técnico electricista"),
        ("tecnico3", "Miguel", "Quispe Rojas", "40000013", "TECNICO_CAMPO", "C-01", "Técnico de campo"),
        ("tecnico4", "Alberto", "Benites Soto", "40000014", "TECNICO_CAMPO", "C-01", "Técnico electricista"),
        ("tecnico5", "José", "Lozano Díaz", "40000015", "TECNICO_CAMPO", "C-03", "Técnico de campo"),
    ]
    for us, nom, ape, dni, rol, cuad, cargo in usuarios:
        u, nuevo = _get_or_create(Usuario, {
            "nombres": nom, "apellidos": ape, "dni": dni, "id_rol": roles[rol].id_rol,
            "id_cuadrilla": cuadrillas[cuad].id_cuadrilla if cuad else None, "cargo": cargo,
            "correo": f"{us}@demo.reyser.local", "matricula": f"MAT-{dni[-3:]}"}, usuario=us)
        if nuevo:
            u.set_password("Demo2026!")
    db.session.flush()

    seds = [
        ("SED-TRU-0428", "Mochica Alta", "Aérea", 160, "TRA-04", "Trujillo Norte", -8.0984, -79.0313),
        ("SED-TRU-0112", "Centro Cívico", "Caseta", 250, "TRA-01", "Trujillo Centro", -8.1116, -79.0287),
        ("SED-TRU-0891", "Huanchaco Bajo", "Subterránea", 400, "TRA-02", "Trujillo Norte", -8.0805, -79.1190),
        ("SED-TRU-0544", "Laredo Sur", "Aérea", 100, "TRA-07", "La Esperanza", -8.0890, -78.9600),
        ("SED-TRU-0275", "Mansiche", "Caseta", 315, "TRA-01", "Trujillo Centro", -8.1030, -79.0400),
        ("SED-TRU-0603", "Las Quintanas", "Aérea", 160, "TRA-03", "Víctor Larco", -8.1200, -79.0350),
        ("SED-TRU-0720", "El Milagro Sur", "Aérea", 75, "TRA-05", "La Esperanza", -8.0520, -79.0500),
    ]
    for cod, den, tipo, kva, ali, sec, lat, lon in seds:
        _get_or_create(Subestacion, {
            "denominacion": den, "tipo_estructura": tipo, "potencia_kva": kva, "alimentador": ali,
            "nivel_tension": "10 kV / 0.23 kV", "direccion": f"Av. de demostración s/n, {sec}",
            "id_sector": sectores[sec].id_sector, "latitud": lat, "longitud": lon}, codigo=cod)

    materiales = [
        ("MAT-0101", "Fusible tipo K 10 A", "Fusible K10, Fusible 10K", "Expulsión, 15 kV", "UND"),
        ("MAT-0102", "Fusible tipo K 15 A", "Fusible K15", "Expulsión, 15 kV", "UND"),
        ("MAT-0210", "Terminal de compresión Cu 70 mm²", "Terminal 70, Terminal cobre 70", "Cobre estañado", "UND"),
        ("MAT-0215", "Conector bimetálico 35-70 mm²", "Conector bimetal", "Al/Cu", "UND"),
        ("MAT-0330", "Varilla de puesta a tierra Cu 5/8\" x 2.4 m", "Pozo a tierra varilla, Varilla PAT", "Copperweld", "UND"),
        ("MAT-0331", "Cemento conductivo", "Thor gel, Gel conductivo", "Bolsa 25 kg", "KG"),
        ("MAT-0400", "Cable NYY 1x70 mm²", "Cable NYY 70", "0.6/1 kV", "M"),
        ("MAT-0510", "Aceite dieléctrico mineral", "Aceite transformador", "Tipo II", "L"),
        ("MAT-0601", "Empaquetadura de neopreno para transformador", "Empaque, Junta neopreno", "Juego completo", "JGO"),
        ("MAT-0705", "Seccionador cut-out 15 kV 100 A", "Cut out, Seccionador fusible", "Polimérico", "UND"),
    ]
    for cod, den, alt, esp, u in materiales:
        _get_or_create(Material, {"denominacion": den, "denominacion_alterna": alt, "especificacion": esp,
                                  "id_unidad": und[u].id_unidad}, codigo=cod)

    partidas = [
        ("P-1201", "Mantenimiento integral de SED aérea", "SED", "2840.00"),
        ("P-1203", "Mantenimiento preventivo de SED caseta", "SED", "1860.00"),
        ("P-1211", "Reposición de fusibles tipo K", "UND", "148.20"),
        ("P-1320", "Mejoramiento de sistema de puesta a tierra", "PTO", "3420.00"),
        ("P-1405", "Inspección termográfica y balance de fases", "SED", "650.00"),
        ("P-1150", "Reemplazo de seccionador bajo carga", "UND", "1285.30"),
    ]
    for cod, desc, u, pu in partidas:
        _get_or_create(Partida, {"descripcion": desc + " (precio de demostración)", "id_unidad": und[u].id_unidad,
                                 "precio_unitario": Decimal(pu), "fecha_vigencia_inicio": date(2026, 1, 1)},
                       codigo=cod)
    db.session.commit()

    if OrdenMantenimiento.query.count():
        click.echo("Ya existen órdenes; no se generan actividades de demostración.")
        return

    jefe = Usuario.query.filter_by(usuario="jefe").first()
    oficina = Usuario.query.filter_by(usuario="oficina").first()
    tipos = TipoTrabajo.query.order_by(TipoTrabajo.id_tipo_trabajo).all()
    subs = Subestacion.query.order_by(Subestacion.id_subestacion).all()
    tobs_foto = TipoObservacion.query.filter_by(nombre=TIPOS_OBSERVACION[1]).first()
    tobs_formato = TipoObservacion.query.filter_by(nombre=TIPOS_OBSERVACION[-1]).first()
    hoy = date.today()
    mes_pasado = (hoy.replace(day=1) - timedelta(days=1)).replace(day=10)

    # (estado de la actividad o None, cuadrilla, días desde hoy)
    plan = [
        (None, "C-02", 1), (None, "C-02", 2), (None, "C-01", 3), (None, None, 5),
        (EST_BORRADOR, "C-02", 0), (EST_OBSERVADO, "C-02", -3),
        (EST_ENVIADO, "C-01", -2), (EST_ENVIADO, "C-03", -1),
        (EST_APROBADO, "C-01", -6), (EST_APROBADO, "C-02", -5), (EST_APROBADO, "C-03", -4),
        ("PREVIO", "C-01", None), ("PREVIO", "C-02", None), ("PREVIO", "C-03", None),
    ]
    expediente_previo = None
    for n, (estado, cuad, dias) in enumerate(plan, 1):
        if estado == "PREVIO":
            fprog = mes_pasado + timedelta(days=n % 5)
        else:
            fprog = hoy + timedelta(days=dias)
            if dias < 0 and fprog.month != hoy.month:
                fprog = hoy.replace(day=1)  # se mantiene dentro del periodo en curso
        sub = subs[n % len(subs)]
        om = OrdenMantenimiento(
            numero=f"OM-{fprog.year}-{1150 + n:05d}", ticket_origen=f"TK-{88000 + n}",
            fecha_emision=fprog - timedelta(days=7), fecha_programada=fprog, turno="08:00 - 13:00",
            id_tipo_trabajo=tipos[n % len(tipos)].id_tipo_trabajo, id_subestacion=sub.id_subestacion,
            id_cuadrilla=cuadrillas[cuad].id_cuadrilla if cuad else None,
            id_usuario_responsable=jefe.id_usuario, protocolo="Protocolo de mantenimiento SED (demo)",
            estado="ASIGNADA" if cuad else "PROGRAMADA")
        db.session.add(om)
        db.session.flush()
        if not estado:
            continue
        c = cuadrillas[cuad]
        tecnico = c.integrantes_activos[0]
        act = Actividad(orden=om, id_subestacion=sub.id_subestacion, id_usuario_registra=tecnico.id_usuario,
                        estado=EST_BORRADOR)
        db.session.add(act)
        db.session.flush()
        inicio = datetime.combine(fprog, datetime.min.time()) + timedelta(hours=8, minutes=15)
        om.estado = "EN_EJECUCION"
        if estado == EST_BORRADOR:
            # Borrador a medias: seguridad y datos, sin fotos (para ver el bloqueo del envío)
            _completar_actividad(app, act, c, tecnico, inicio, rnd, fotos=False)
            act.fecha_fin = None
            continue
        _completar_actividad(app, act, c, tecnico, inicio, rnd)
        hist = [(None, EST_BORRADOR, tecnico), (EST_BORRADOR, EST_ENVIADO, tecnico)]
        act.estado = EST_ENVIADO
        act.fecha_envio = act.fecha_fin + timedelta(minutes=20)
        if estado == EST_OBSERVADO:
            act.estado = EST_OBSERVADO
            hist.append((EST_ENVIADO, EST_OBSERVADO, jefe))
            db.session.add(Observacion(actividad=act, id_tipo_observacion=tobs_foto.id_tipo_observacion, id_usuario_atiende=jefe.id_usuario,
                                       ambito="INTERNA", fecha_recepcion=act.fecha_envio + timedelta(hours=2),
                                       descripcion="La fotografía 'Después del trabajo' no muestra el tablero BT. "
                                                   "Remitir nueva toma."))
        if estado in (EST_APROBADO, "PREVIO"):
            act.estado = EST_APROBADO
            act.fecha_aprobacion = act.fecha_envio + timedelta(hours=3)
            act.id_usuario_aprueba = jefe.id_usuario
            om.estado = "EJECUTADA"
            hist.append((EST_ENVIADO, EST_APROBADO, jefe))
            partida = Partida.query.order_by(Partida.id_partida).all()[n % 6]
            if estado == "PREVIO" or n != 11:  # una aprobada queda sin partida, como en el mockup
                act.partidas.append(ActividadPartida(id_partida=partida.id_partida, metrado=Decimal("1"),
                                                     precio_unitario_aplicado=partida.precio_unitario,
                                                     importe=partida.precio_unitario))
        if estado == "PREVIO":
            if expediente_previo is None:
                per = f"{mes_pasado.year:04d}-{mes_pasado.month:02d}"
                expediente_previo = Expediente(
                    codigo=f"EXP-{per.replace('-', '')}-01", periodo=per, id_usuario_genera=oficina.id_usuario,
                    fecha_generacion=datetime.combine(mes_pasado, datetime.min.time()) + timedelta(days=12),
                    estado="REMITIDO")
                expediente_previo.fecha_remision = expediente_previo.fecha_generacion + timedelta(days=1)
                db.session.add(expediente_previo)
                db.session.flush()
            act.estado = EST_CONSOLIDADO
            act.expediente = expediente_previo
            hist.append((EST_APROBADO, EST_CONSOLIDADO, oficina))
        for ant, nue, u in hist:
            db.session.add(HistorialEstado(actividad=act, estado_anterior=ant, estado_nuevo=nue,
                                           id_usuario=u.id_usuario, fecha=act.fecha_envio or datetime.now()))
    if expediente_previo:
        db.session.flush()
        expediente_previo.recalcular_importe()
        db.session.add(Observacion(expediente=expediente_previo, id_tipo_observacion=tobs_formato.id_tipo_observacion,
                                   id_usuario_atiende=oficina.id_usuario, ambito="CLIENTE",
                                   descripcion="El cliente solicita el índice de evidencias en el anexo.",
                                   fecha_recepcion=expediente_previo.fecha_remision + timedelta(days=2),
                                   fecha_subsanacion=expediente_previo.fecha_remision + timedelta(days=3),
                                   estado="SUBSANADA"))
    db.session.commit()


def registrar_comandos(app):
    @app.cli.command("init-db")
    def init_db():
        """Crea todas las tablas (no borra datos existentes)."""
        db.create_all()
        click.echo("Tablas creadas / verificadas en la base de datos.")

    @app.cli.command("seed-base")
    def seed_base():
        """Carga los catálogos base definidos en el informe."""
        cargar_base()
        click.echo("Catálogos base cargados.")

    @app.cli.command("create-admin")
    @click.option("--usuario", prompt=True)
    @click.option("--dni", prompt="DNI (8 dígitos)")
    @click.option("--nombres", prompt=True)
    @click.option("--apellidos", prompt=True)
    def create_admin(usuario, dni, nombres, apellidos):
        """Crea una cuenta con perfil Administrador."""
        cargar_base()
        if Usuario.query.filter((Usuario.usuario == usuario) | (Usuario.dni == dni)).first():
            raise click.ClickException("Ya existe un usuario con ese nombre o DNI.")
        clave = getpass.getpass("Contraseña: ")
        if len(clave) < 8:
            raise click.ClickException("La contraseña debe tener al menos 8 caracteres.")
        rol = Rol.query.filter_by(nombre="ADMINISTRADOR").first()
        u = Usuario(usuario=usuario, dni=dni, nombres=nombres, apellidos=apellidos,
                    id_rol=rol.id_rol, cargo="Administrador")
        u.set_password(clave)
        db.session.add(u)
        db.session.commit()
        click.echo(f"Administrador '{usuario}' creado.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Carga datos ficticios de demostración (usuarios con clave Demo2026!)."""
        cargar_demo(app)
        click.echo("Datos de demostración cargados. Usuarios: admin, jefe, oficina, consulta, "
                   "tecnico1..tecnico5 — contraseña: Demo2026!")

    @app.cli.command("drop-db")
    @click.confirmation_option(prompt="Se BORRARÁN todas las tablas y sus datos. ¿Continuar?")
    def drop_db():
        db.drop_all()
        click.echo("Tablas eliminadas.")

    @app.cli.command("export-schema")
    def export_schema():
        """Escribe sql/schema.sql con el DDL de PostgreSQL generado desde los modelos."""
        dialecto = postgresql.dialect()
        partes = ["-- Esquema generado desde app/models.py (PostgreSQL 16 / Neon)\n"
                  "-- Ejecutable con: psql \"$DATABASE_URL\" -f sql/schema.sql\n"]
        for tabla in db.metadata.sorted_tables:
            partes.append(str(CreateTable(tabla).compile(dialect=dialecto)).strip() + ";\n")
            for idx in tabla.indexes:
                partes.append(str(CreateIndex(idx).compile(dialect=dialecto)).strip() + ";\n")
        ruta = os.path.join(os.path.dirname(app.root_path), "sql", "schema.sql")
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write("\n".join(partes))
        click.echo(f"Esquema escrito en {ruta}")

    @app.cli.command("check-db")
    def check_db():
        """Verifica la conexión y muestra a qué base de datos está conectada la app."""
        fila = db.session.execute(text(
            "select current_database(), current_user, inet_server_addr()::text, version()")).one()
        url = db.engine.url
        click.echo("Conexión correcta.")
        click.echo(f"  Host (según .env): {url.host}")
        click.echo(f"  Base de datos:     {fila[0]}")
        click.echo(f"  Rol de conexión:   {fila[1]}")
        click.echo(f"  Servidor:          {fila[3].split(' on ')[0]}")
        try:
            n = db.session.execute(text("select count(*) from usuario")).scalar()
            click.echo(f"  Usuarios en la tabla usuario: {n}")
        except Exception:  # noqa: BLE001 - las tablas aún no existen
            db.session.rollback()
            click.echo("  La tabla usuario no existe todavía: ejecute 'flask --app wsgi init-db'.")

    @app.cli.command("listar-usuarios")
    def listar_usuarios():
        """Lista los usuarios de la base a la que está conectada la app."""
        usuarios = Usuario.query.order_by(Usuario.usuario).all()
        if not usuarios:
            click.echo("No hay usuarios. Cree uno con 'flask --app wsgi create-admin'.")
            return
        click.echo(f"{'USUARIO':<18}{'PERFIL':<20}{'ESTADO':<10}{'HASH':<10}NOMBRE")
        for u in usuarios:
            hash_ok = "BCrypt" if (u.contrasena_hash or "").startswith(("$2a$", "$2b$", "$2y$")) else "INVÁLIDO"
            click.echo(f"{u.usuario:<18}{u.rol.etiqueta:<20}{'Activo' if u.estado else 'INACTIVO':<10}"
                       f"{hash_ok:<10}{u.nombre_completo}")

    @app.cli.command("cambiar-clave")
    @click.argument("usuario")
    def cambiar_clave(usuario):
        """Asigna una nueva contraseña a USUARIO y reactiva la cuenta."""
        u = Usuario.query.filter(db.func.lower(Usuario.usuario) == usuario.strip().lower()).first()
        if not u:
            existentes = ", ".join(x.usuario for x in Usuario.query.order_by(Usuario.usuario).limit(20)) or "ninguno"
            raise click.ClickException(f"No existe el usuario '{usuario}'. Usuarios en esta base: {existentes}")
        clave = getpass.getpass("Nueva contraseña: ")
        if len(clave) < 8:
            raise click.ClickException("La contraseña debe tener al menos 8 caracteres.")
        if clave != getpass.getpass("Repita la contraseña: "):
            raise click.ClickException("Las contraseñas no coinciden.")
        u.set_password(clave)
        u.estado = True
        db.session.commit()
        click.echo(f"Contraseña de '{u.usuario}' actualizada y cuenta activa.")