"""Pruebas de carga y rendimiento — Registro SED y Equipos.

Simula a los cuatro perfiles que usan la plataforma a la vez:

    Técnico de campo   (peso 5)  bandeja, pasos del registro, buscador de materiales
    Jefe de área       (peso 2)  resumen, bandeja de revisión, fichas, indicadores
    Oficina técnica    (peso 2)  valorización, consolidación, expedientes, exportación
    Consulta           (peso 1)  consulta de actividades con filtros, fichas

Por defecto la prueba es de SOLO LECTURA. Para incluir escritura (el técnico
guarda los datos técnicos de un borrador) defina LOCUST_ESCRITURA=1, y hágalo
solo contra una base de prueba (por ejemplo, una branch de Neon con seed-demo).

Variables de entorno opcionales:
    LOCUST_CLAVE       contraseña de las cuentas (por defecto Demo2026!, la de seed-demo)
    LOCUST_TECNICOS    usuarios técnicos separados por coma (por defecto tecnico1..tecnico5)
    LOCUST_JEFE, LOCUST_OFICINA, LOCUST_CONSULTA   usuario de cada perfil
    LOCUST_ESCRITURA   1 para activar las tareas que modifican datos
"""
import itertools
import os
import random
import re
import threading
from datetime import datetime, timedelta

from locust import HttpUser, between, events, task

CLAVE = os.environ.get("LOCUST_CLAVE", "Demo2026!")
TECNICOS = [t.strip() for t in os.environ.get(
    "LOCUST_TECNICOS", "tecnico1,tecnico2,tecnico3,tecnico4,tecnico5").split(",") if t.strip()]
JEFE = os.environ.get("LOCUST_JEFE", "jefe")
OFICINA = os.environ.get("LOCUST_OFICINA", "oficina")
CONSULTA = os.environ.get("LOCUST_CONSULTA", "consulta")
ESCRITURA = os.environ.get("LOCUST_ESCRITURA", "0") == "1"

RE_CSRF_INPUT = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
RE_CSRF_META = re.compile(r'<meta name="csrf-token" content="([^"]+)"')

_ciclo_tecnicos = itertools.cycle(TECNICOS)
_candado = threading.Lock()


def siguiente_tecnico():
    with _candado:
        return next(_ciclo_tecnicos)


def ids(patron, html):
    return sorted({int(x) for x in re.findall(patron, html or "")})


@events.init_command_line_parser.add_listener
def _ayuda(parser):
    parser.description = "Prueba de carga de la plataforma Registro SED y Equipos"


@events.test_start.add_listener
def _inicio(environment, **_):
    modo = "LECTURA y ESCRITURA" if ESCRITURA else "solo LECTURA"
    print(f"\n>>> Prueba en modo {modo} contra {environment.host}\n")


class UsuarioPlataforma(HttpUser):
    """Base común: inicio de sesión con token CSRF y lectura del token de cada página."""
    abstract = True
    wait_time = between(2, 6)   # pausa entre acciones de una persona real
    usuario = None

    def on_start(self):
        self.csrf = None
        self.iniciar_sesion()

    def iniciar_sesion(self):
        with self.client.get("/login", name="/login [GET]", catch_response=True) as r:
            m = RE_CSRF_INPUT.search(r.text or "")
            if not m:
                r.failure("No se encontró el token CSRF en /login (¿la sesión ya estaba iniciada?)")
                return
        with self.client.post("/login", name="/login [POST]", allow_redirects=False, catch_response=True,
                              data={"usuario": self.usuario, "contrasena": CLAVE, "csrf_token": m.group(1)}) as resp:
            if resp.status_code != 302:
                resp.failure(f"Inicio de sesión fallido para '{self.usuario}' (HTTP {resp.status_code}). "
                             "Revise LOCUST_CLAVE y que existan las cuentas.")
                self.stop()

    def abrir(self, url, nombre=None):
        """GET que valida que la sesión siga activa y guarda el token CSRF de la página."""
        with self.client.get(url, name=nombre or url, catch_response=True) as r:
            if r.status_code == 200 and "/login" in r.url:
                r.failure("La sesión expiró: el servidor redirigió al login")
                self.iniciar_sesion()
            elif r.status_code == 200:
                m = RE_CSRF_META.search(r.text)
                if m:
                    self.csrf = m.group(1)
                r.success()
            return r


# ---------------------------------------------------------------------------
class TecnicoCampo(UsuarioPlataforma):
    weight = 5

    def on_start(self):
        self.usuario = siguiente_tecnico()
        super().on_start()
        self.actividades = []
        self.actualizar_bandeja()

    def actualizar_bandeja(self):
        r = self.abrir("/campo/bandeja?tab=registro", "/campo/bandeja?tab=registro")
        self.actividades = ids(r"/campo/actividad/(\d+)", r.text)

    @task(3)
    def menu(self):
        self.abrir("/campo/", "/campo/ [menú]")

    @task(4)
    def bandeja(self):
        tab = random.choice(["asignadas", "registro", "observadas", "enviadas"])
        r = self.abrir(f"/campo/bandeja?tab={tab}", "/campo/bandeja?tab=[pestaña]")
        if tab == "registro":
            self.actividades = ids(r"/campo/actividad/(\d+)", r.text)

    @task(6)
    def recorrer_pasos(self):
        if not self.actividades:
            self.actualizar_bandeja()
            return
        aid = random.choice(self.actividades)
        self.abrir(f"/campo/actividad/{aid}", "/campo/actividad/[id]")
        for paso in ("seguridad", "datos", "materiales", "evidencias", "validacion"):
            self.abrir(f"/campo/actividad/{aid}/{paso}", f"/campo/actividad/[id]/{paso}")

    @task(4)
    def buscar_material(self):
        termino = random.choice(["fus", "cable", "terminal", "aceite", "varilla", "con", ""])
        self.client.get(f"/api/materiales?q={termino}", name="/api/materiales?q=[texto]")

    @task(2)
    def completitud(self):
        if self.actividades:
            aid = random.choice(self.actividades)
            self.client.get(f"/api/actividades/{aid}/completitud", name="/api/actividades/[id]/completitud")

    @task(1)
    def evidencias(self):
        self.abrir("/campo/evidencias", "/campo/evidencias")

    @task(2)
    def guardar_datos_tecnicos(self):
        """Escritura: guarda el paso 2 de un borrador (solo con LOCUST_ESCRITURA=1)."""
        if not ESCRITURA or not self.actividades:
            return
        aid = random.choice(self.actividades)
        r = self.abrir(f"/campo/actividad/{aid}/datos", "/campo/actividad/[id]/datos")
        if r.status_code != 200 or "<fieldset disabled>" in r.text or not self.csrf:
            return  # el registro ya fue enviado y no es editable
        inicio = datetime.now().replace(second=0, microsecond=0) - timedelta(hours=4)
        datos = {
            "csrf_token": self.csrf,
            "fecha_inicio": inicio.strftime("%Y-%m-%dT%H:%M"),
            "fecha_fin": (inicio + timedelta(hours=3, minutes=30)).strftime("%Y-%m-%dT%H:%M"),
            "descripcion": "Limpieza de aisladores y ajuste de conexiones (prueba de carga)",
            "accion": "guardar",
        }
        for mid, vmin, vmax in re.findall(
                r'name="medicion_(\d+)"[^>]*data-min="([^"]*)" data-max="([^"]*)"', r.text):
            if vmin and vmax:
                valor = (float(vmin) + float(vmax)) / 2
            elif vmax:
                valor = float(vmax) * 0.8
            else:
                valor = 150
            datos[f"medicion_{mid}"] = f"{valor:.1f}"
        with self.client.post(f"/campo/actividad/{aid}/datos", data=datos, name="/campo/actividad/[id]/datos [POST]",
                              allow_redirects=False, catch_response=True) as resp:
            if resp.status_code != 302:
                resp.failure(f"Guardado rechazado (HTTP {resp.status_code})")


# ---------------------------------------------------------------------------
class JefeArea(UsuarioPlataforma):
    weight = 2
    usuario = JEFE

    def on_start(self):
        super().on_start()
        self.pendientes, self.fichas = [], []

    @task(3)
    def resumen(self):
        self.abrir("/resumen", "/resumen")

    @task(4)
    def bandeja_revision(self):
        estado = random.choice(["ENVIADO", "OBSERVADO", "TODOS"])
        r = self.abrir(f"/revision/?estado={estado}", "/revision/?estado=[estado]")
        self.pendientes = ids(r"/revision/(\d+)\"", r.text)

    @task(3)
    def revisar_registro(self):
        if self.pendientes:
            aid = random.choice(self.pendientes)
            self.abrir(f"/revision/{aid}", "/revision/[id]")

    @task(3)
    def consulta(self):
        r = self.abrir("/consulta/", "/consulta/")
        self.fichas = ids(r"/consulta/actividad/(\d+)\"", r.text)

    @task(2)
    def ficha(self):
        if self.fichas:
            self.abrir(f"/consulta/actividad/{random.choice(self.fichas)}", "/consulta/actividad/[id]")

    @task(2)
    def indicadores(self):
        self.abrir("/indicadores/", "/indicadores/")

    @task(1)
    def ordenes(self):
        self.abrir("/admin/ordenes", "/admin/ordenes")


# ---------------------------------------------------------------------------
class OficinaTecnica(UsuarioPlataforma):
    weight = 2
    usuario = OFICINA

    def on_start(self):
        super().on_start()
        self.expedientes = []

    @task(4)
    def valorizacion(self):
        filtro = random.choice(["todas", "valorizadas", "pendientes"])
        self.abrir(f"/produccion/valorizacion?filtro={filtro}", "/produccion/valorizacion?filtro=[filtro]")

    @task(2)
    def consolidacion(self):
        self.abrir("/produccion/consolidacion", "/produccion/consolidacion")

    @task(2)
    def expedientes_lista(self):
        r = self.abrir("/produccion/expedientes", "/produccion/expedientes")
        self.expedientes = ids(r"/produccion/expedientes/(\d+)\"", r.text)

    @task(2)
    def expediente(self):
        if self.expedientes:
            self.abrir(f"/produccion/expedientes/{random.choice(self.expedientes)}", "/produccion/expedientes/[id]")

    @task(1)
    def exportar_excel(self):
        """Operación pesada: genera el consolidado en Excel (no modifica datos)."""
        if not self.expedientes:
            return
        eid = random.choice(self.expedientes)
        r = self.abrir(f"/produccion/expedientes/{eid}/exportar", "/produccion/expedientes/[id]/exportar")
        if r.status_code != 200 or not self.csrf:
            return
        with self.client.post(f"/produccion/expedientes/{eid}/exportar", name="/produccion/expedientes/[id]/exportar [xlsx]",
                              data={"csrf_token": self.csrf, "formato": "xlsx",
                                    "modulos": ["resumen", "materiales", "mediciones", "valorizacion", "evidencias"]},
                              catch_response=True) as resp:
            if resp.status_code != 200 or not resp.content.startswith(b"PK"):
                resp.failure("La exportación no devolvió un archivo Excel válido")

    @task(1)
    def catalogo(self):
        self.abrir("/admin/catalogos/materiales", "/admin/catalogos/[catálogo]")


# ---------------------------------------------------------------------------
class PerfilConsulta(UsuarioPlataforma):
    weight = 1
    usuario = CONSULTA

    def on_start(self):
        super().on_start()
        self.fichas = []

    @task(4)
    def buscar(self):
        estado = random.choice(["", "APROBADO", "CONSOLIDADO", "ENVIADO"])
        texto = random.choice(["", "SED", "OM-"])
        r = self.abrir(f"/consulta/?estado={estado}&texto={texto}", "/consulta/?[filtros]")
        self.fichas = ids(r"/consulta/actividad/(\d+)\"", r.text)

    @task(3)
    def ficha(self):
        if self.fichas:
            self.abrir(f"/consulta/actividad/{random.choice(self.fichas)}", "/consulta/actividad/[id]")

    @task(2)
    def indicadores(self):
        self.abrir("/indicadores/", "/indicadores/")
