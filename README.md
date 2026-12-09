# Registro SED y Equipos — REYSER Ingenieros S.R.L.

Plataforma web para el registro de actividades, evidencias y producción del área de
SED y Equipos, construida a partir del informe final (Actividades 10 a 18) y de los
31 mockups aprobados.

**Tecnologías:** Python 3.11+ · Flask 3 · Jinja2 · Bootstrap 5.3 (responsivo) ·
SQLAlchemy 2 · PostgreSQL en **Neon** (driver psycopg 3).

Bootstrap, Bootstrap Icons, Chart.js y la fuente Inter vienen incluidos en
`app/static/vendor/`: la aplicación no depende de CDN externos, lo que conviene al
técnico que trabaja con conectividad intermitente.

---

## 1. Puesta en marcha

### 1.1 Crear la base en Neon
1. En <https://console.neon.tech> cree un proyecto (PostgreSQL 16 o superior).
2. Pulse **Connect** y copie la *connection string*. Por defecto Neon muestra la
   cadena **pooled** (host con `-pooler`), que es la recomendada para la aplicación.
   Tiene esta forma:
   `postgresql://usuario:clave@ep-xxxx-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require`

La aplicación se conecta a Neon con esa cadena por el protocolo de PostgreSQL
cifrado con TLS. `app/config.py` la adapta sola al driver psycopg 3 y conserva
`sslmode` y `channel_binding`. Como el pooler de Neon trabaja en modo transacción,
se desactivan las sentencias preparadas del lado del servidor y se verifica cada
conexión antes de usarla (Neon suspende el cómputo por inactividad).

### 1.2 Instalar y configurar
```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows
.venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env        # en Windows: copy .env.example .env
```
Edite `.env` y complete como mínimo `DATABASE_URL` y `SECRET_KEY`.

### 1.3 Crear las tablas y los datos iniciales
```bash
flask --app wsgi check-db       # verifica la conexión con Neon
flask --app wsgi init-db        # crea las 25 tablas
flask --app wsgi seed-base      # perfiles, tipos de evidencia, documentos de seguridad,
                                # unidades, parámetros de medición, motivos de observación
flask --app wsgi create-admin   # cuenta del administrador
```
Como alternativa a `init-db` puede ejecutar el DDL directamente:
`psql "$DATABASE_URL" -f sql/schema.sql`.

**Datos de demostración (opcional):** `flask --app wsgi seed-demo` carga
subestaciones, materiales, partidas, órdenes y actividades **ficticias**, con
fotografías y PDF de relleno. Los precios de las partidas son inventados. Usuarios
creados (contraseña `Demo2026!`): `admin`, `jefe`, `oficina`, `consulta` y
`tecnico1` a `tecnico5`. No lo ejecute en la base de producción.

### 1.4 Ejecutar
```bash
flask --app wsgi run --debug                 # desarrollo: http://127.0.0.1:5000
gunicorn -w 3 -b 0.0.0.0:8000 wsgi:app       # producción en Linux
waitress-serve --port=8000 wsgi:app          # producción en Windows
```
Para que el técnico capture fotos y ubicación desde el navegador del móvil, publique
la aplicación con **HTTPS** (los navegadores bloquean la geolocalización en HTTP) y
active `SESSION_COOKIE_SECURE=1`.

**Fotografías y documentos:** se guardan en `UPLOAD_FOLDER` (decisión DA-04). En
servicios con disco efímero (Render, Railway, Heroku y similares) monte un volumen
persistente en esa ruta; si no, los archivos se pierden en cada despliegue.

---

## 2. Estructura
```
app/
  __init__.py          fábrica de la aplicación, filtros Jinja y manejo de errores
  config.py            configuración (cadena de Neon, almacén, indicadores)
  models.py            25 tablas (modelo ER de la Actividad 10 + extensiones)
  permisos.py          matriz de permisos por perfil (Tabla 23)
  audit.py             bitácora automática de INSERT/UPDATE/DELETE (RNF-10)
  cli.py               comandos init-db, seed-base, create-admin, seed-demo, export-schema
  services/
    registro.py        validación de completitud RV-01…RV-08 y máquina de estados
    archivos.py        compresión de fotos, hash SHA-256 y almacén de archivos
  blueprints/
    auth.py            PT-01 inicio de sesión
    main.py            PT-02 menú / resumen; entrega protegida de archivos
    campo.py           PT-03 a PT-09 (vista del técnico)
    revision.py        PT-10, PT-11
    consulta.py        PT-12, ficha de actividad, descarga del lote de evidencias
    produccion.py      PT-13 valorización, PT-14 consolidación, PT-15 exportación
    indicadores.py     PT-16
    admin.py           PT-17 usuarios, PT-18 catálogos, PT-19 órdenes, PT-20 bitácora
    api.py             servicios JSON (catálogo de materiales, completitud, evidencias)
  templates/           Jinja2: vista de campo (móvil) y vista de escritorio
  static/              CSS, JS y librerías incluidas
sql/schema.sql         DDL de PostgreSQL generado desde los modelos
wsgi.py                punto de entrada
```

---

## 3. Trazabilidad con el informe

| Elemento del informe | Implementación |
|---|---|
| Perfiles y Tabla 23 (matriz de permisos) | `permisos.py`; el menú lateral muestra solo lo habilitado y cada ruta devuelve 403 si el perfil no tiene permiso |
| RN-01, RN-02, RV-01…RV-08 (Tabla 27) | `services/registro.py`. Se evalúan **en el servidor** (DA-06), tanto al mostrar el paso 5 como al enviar |
| Estados ES-01…ES-05 (Tabla 28) | Máquina de estados con transiciones permitidas e historial con usuario y fecha |
| RN-03 Participantes = charla | Los participantes se marcan en el paso 1 entre los integrantes de la cuadrilla |
| RN-05 Catálogo de materiales | Buscador sobre el catálogo vigente; no admite texto libre |
| RN-06 Fotografía ligada a la actividad | Hash SHA-256 único: la misma foto no puede usarse en otro registro |
| RN-07 Registro enviado no editable | Solo se edita en borrador u observado |
| RN-08 Motivo de observación | Obligatorio, desde el catálogo de motivos (parametrizable, P-06) |
| RN-10 / RN-11 | Solo se valoriza y consolida lo aprobado; un periodo remitido no admite nuevas actividades |
| RN-12 | El técnico solo ve las órdenes y archivos de su cuadrilla |
| Tabla 26 (tipos de evidencia) | Cargada por `seed-base`; la obligatoriedad se edita en Catálogos |
| RNF-04 Compresión de fotos | Redimensionado a 1600 px y JPEG calidad 80 (configurable) |
| RNF-08 Contraseñas | BCrypt (12 rondas) |
| RNF-10 Bitácora | Automática para toda la aplicación, con filtros y exportación CSV |
| Tabla 14 (indicadores) | IND-01, IND-03, IND-04 e IND-06 se calculan con los datos de la plataforma |

---

## 4. Decisiones y diferencias respecto del informe (revíselas)

1. **Estados de la actividad.** El script SQL de la Figura 17 usa
   `EN_REGISTRO / CERRADA_EN_CAMPO / REVISADA / INCLUIDA_EN_EXPEDIENTE`, mientras que
   la Tabla 28 (posterior) define Borrador, Enviado, Observado, Aprobado y
   Consolidado. Se siguió la **Tabla 28**, porque incluye el estado Observado que el
   flujo de revisión necesita.
2. **Tablas añadidas al modelo ER** (marcadas como `[Extensión]` en `models.py`):
   `cuadrilla` (para RN-12 y la asignación de órdenes), `tipo_trabajo`,
   `tipo_medicion` y `medicion` (las pantallas registran mediciones que el ER no
   modelaba) e `historial_estado` (Actividad 18). En `observacion` se agregaron
   `id_actividad` y `ambito` para distinguir las observaciones internas de las del
   cliente.
3. **Arquitectura.** El informe planteó una API REST con token firmado (DA-01,
   DA-03). Esta entrega, según lo solicitado, genera las vistas en el servidor con
   Flask y Jinja2 y usa sesión con cookie (Flask-Login) y protección CSRF. Se
   incluyen algunos servicios JSON en `/api` para las funciones que lo requieren.
4. **Modo sin conexión.** Los mockups muestran sincronización fuera de línea; no está
   implementada. La interfaz avisa cuando el dispositivo pierde la señal, y los pasos
   del registro se guardan por separado para no perder lo avanzado.
5. **Rangos de tolerancia de las mediciones.** Se tomaron de los mockups
   (220 V ± 5 %, puesta a tierra < 25 Ω, temperatura < 65 °C). **No están verificados
   contra la norma vigente**; ajústelos en *Catálogos › Parámetros de medición*.
6. **Línea base de los indicadores.** El informe dejó esos valores por consignar, por
   eso no se fija ninguna cifra en el código: se cargan en `.env` (`LB_IND0x_…`,
   `META_IND01_HORAS`). IND-02, IND-05 e IND-07 no se calculan porque dependen de
   registros que la plataforma no captura.
7. **Recuperación de contraseña.** La restablece el administrador (no se configuró
   envío de correo).

---

## 5. Comandos útiles
```bash
flask --app wsgi export-schema   # regenera sql/schema.sql
flask --app wsgi drop-db         # BORRA todas las tablas (pide confirmación)
```
# Pruebas de carga y rendimiento con Locust

Simula a varias personas usando la plataforma al mismo tiempo y mide tiempos de
respuesta, peticiones por segundo y errores.

| Perfil simulado | Proporción | Qué hace |
|---|---|---|
| Técnico de campo | 5 de cada 10 | Menú, bandeja, recorre los 5 pasos de un registro, busca materiales |
| Jefe de área | 2 de cada 10 | Resumen, bandeja de revisión, fichas, indicadores, órdenes |
| Oficina técnica | 2 de cada 10 | Valorización, consolidación, expedientes y exportación a Excel |
| Consulta | 1 de cada 10 | Búsqueda con filtros, fichas, indicadores |

Por defecto la prueba **solo lee**. Con `LOCUST_ESCRITURA=1` el técnico además
guarda los datos técnicos de sus borradores.

> **Use una base de prueba.** Cree una *branch* en Neon (Branches › New branch),
> ejecute `flask --app wsgi init-db` y `flask --app wsgi seed-demo` sobre ella y
> apunte la `DATABASE_URL` del `.env` a esa branch mientras dure la prueba. Las
> cuentas simuladas son las de `seed-demo` (contraseña `Demo2026!`).

---

## Paso a paso en Visual Studio Code

Necesitará **dos terminales**: una para la aplicación y otra para Locust.
Ábralas con **Terminal › Nueva terminal** (o el botón **+** del panel de terminal).

### 1. Instalar Locust (una sola vez)
En la primera terminal, con el entorno virtual activo (`(.venv)` al inicio):
```powershell
pip install -r pruebas_carga/requirements-locust.txt
```

### 2. Terminal 1 — arrancar la aplicación con un servidor de producción
No use `flask run` para medir: es un servidor de desarrollo y daría tiempos peores.
```powershell
# Windows
waitress-serve --port=5000 --threads=8 wsgi:app
# Linux / macOS
gunicorn -w 4 -b 127.0.0.1:5000 wsgi:app
```
Déjela abierta. Compruebe en el navegador que http://127.0.0.1:5000 responde.

### 3. Terminal 2 — lanzar Locust
```powershell
.venv\Scripts\activate
cd pruebas_carga
locust
```
Abra **http://localhost:8089**. La pantalla ya trae los valores de `locust.conf`
(30 usuarios, 3 nuevos por segundo, host `http://127.0.0.1:5000`). Pulse **Start**.

Pestañas útiles: **Statistics** (tiempos por pantalla), **Charts** (gráficos en
vivo), **Failures** (errores) y **Download Data** (reporte HTML y CSV).

### 4. Con escritura (opcional)
```powershell
# Windows PowerShell
$env:LOCUST_ESCRITURA="1"; locust
# Linux / macOS
LOCUST_ESCRITURA=1 locust
```

---

## Escenarios sugeridos (sin interfaz, con reporte automático)

Desde la carpeta `pruebas_carga`:

```powershell
# Carga normal: 30 usuarios durante 5 minutos
locust --headless -u 30 -r 3 -t 5m --html reporte_carga.html --csv carga

# Carga alta: 100 usuarios durante 5 minutos
locust --headless -u 100 -r 10 -t 5m --html reporte_alta.html --csv alta

# Estrés: subir hasta 300 usuarios para encontrar el punto de quiebre
locust --headless -u 300 -r 5 -t 10m --html reporte_estres.html --csv estres
```
Cada comando deja un `reporte_*.html` que puede abrir en el navegador y adjuntar
al informe, y archivos `*_stats.csv` para tablas y gráficos en Excel.

Para probar la app desplegada, cambie el host:
`locust --host https://su-app.ejemplo.com`. Pruebe solo aplicaciones propias y
tenga en cuenta los límites del plan gratuito de su hosting y de Neon.

---

## Cómo leer los resultados

| Métrica | Qué significa |
|---|---|
| **# Requests / RPS** | Peticiones atendidas en total y por segundo |
| **# Fails** | Errores: respuestas 4xx/5xx o validaciones fallidas del script. Debe ser 0 |
| **Median / 95%ile** | La mitad de las peticiones tardó menos que la mediana; el 95 % menos que el percentil 95 |
| **Max** | El peor caso observado |

- **Inicio de sesión (`/login [POST]`) es la operación más lenta a propósito**:
  las contraseñas se verifican con BCrypt de 12 rondas (RNF-08), que está
  diseñado para ser costoso y frenar ataques de fuerza bruta. Cada usuario
  simulado inicia sesión una sola vez.
- Si Locust y la aplicación corren en la misma PC, compiten por el procesador:
  con muchos usuarios el límite puede ser su máquina y no la aplicación.
- La base está en Neon, así que los tiempos incluyen la latencia de internet
  hasta la base, aunque la aplicación corra en local.

### Referencia (prueba en el entorno de desarrollo)
30 usuarios, 60 s, app en local con PostgreSQL local, escritura activada:
601 peticiones, **0 fallos**, mediana 22 ms, percentil 95 de 250 ms (dominado por
el inicio de sesión). Con Neon los tiempos serán mayores por la latencia de red.

---

## Si algo falla

- **"Inicio de sesión fallido para 'tecnico1'"**: la base no tiene las cuentas de
  `seed-demo` o la contraseña es otra. Defina las suyas:
  ```powershell
  $env:LOCUST_CLAVE="SuClave"; $env:LOCUST_TECNICOS="tec1,tec2"; $env:LOCUST_JEFE="jefe"
  ```
- **La página http://localhost:8089 no abre**: inicie Locust con
  `locust --web-host 127.0.0.1` y entre a http://127.0.0.1:8089.
- **ConnectionRefusedError**: la aplicación no está corriendo en la terminal 1 o
  usa otro puerto distinto al `host` de `locust.conf`.
- **Muchos errores 500 con muchos usuarios**: suele ser el límite de conexiones
  de la base. Ajuste `DB_POOL_SIZE` y `DB_MAX_OVERFLOW` en el `.env`.