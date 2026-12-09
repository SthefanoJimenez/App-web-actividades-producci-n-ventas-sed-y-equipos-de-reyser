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
