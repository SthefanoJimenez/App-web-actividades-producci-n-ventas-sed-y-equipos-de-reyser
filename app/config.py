"""Configuración de la aplicación.

Todos los valores sensibles se leen de variables de entorno (archivo .env en
desarrollo). La base de datos es PostgreSQL alojado en Neon: se usa la cadena de
conexión que entrega la consola de Neon (Connection string).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _normalizar_url_bd(url: str | None) -> str | None:
    """Adapta la cadena de Neon al driver psycopg 3 de SQLAlchemy.

    Neon entrega cadenas con el esquema ``postgresql://`` o ``postgres://``.
    SQLAlchemy necesita ``postgresql+psycopg://`` para usar psycopg 3.
    Si la cadena no indica ``sslmode`` se fuerza ``require`` (Neon exige TLS).
    """
    if not url:
        return url
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    es_local = any(h in url for h in ("@localhost", "@127.0.0.1", "@/"))
    if "sslmode=" not in url and not es_local:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    # Se conserva channel_binding=require (Neon lo incluye por defecto): psycopg 3
    # usa libpq >= 13, que lo soporta.
    return url


def _float_o_none(nombre: str):
    valor = os.environ.get(nombre)
    try:
        return float(valor) if valor not in (None, "") else None
    except ValueError:
        return None


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "cambie-esta-clave-en-produccion")

    SQLALCHEMY_DATABASE_URI = _normalizar_url_bd(os.environ.get("DATABASE_URL"))
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Neon suspende el cómputo por inactividad: se verifica la conexión antes de
    # usarla y se reciclan las conexiones para no reutilizar sockets cerrados.
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "pool_size": int(os.environ.get("DB_POOL_SIZE", 5)),
        "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", 5)),
        # El pooler de Neon (PgBouncer en modo transacción) no conserva sentencias
        # preparadas del lado del servidor entre transacciones: se desactivan.
        "connect_args": {"prepare_threshold": None},
    }

    # Almacén de evidencias (DA-04): archivos en un volumen, referencia en BD.
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", str(BASE_DIR / "instance" / "uploads"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", 20)) * 1024 * 1024
    FOTO_MAX_LADO_PX = int(os.environ.get("FOTO_MAX_LADO_PX", 1600))  # RNF-04
    FOTO_CALIDAD_JPEG = int(os.environ.get("FOTO_CALIDAD_JPEG", 80))

    REMEMBER_COOKIE_DURATION = 60 * 60 * 24 * 7
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    WTF_CSRF_TIME_LIMIT = None

    # Identidad mostrada en la interfaz
    EMPRESA = os.environ.get("EMPRESA", "REYSER Ingenieros S.R.L.")
    SEDE = os.environ.get("SEDE", "Trujillo")
    CLIENTE = os.environ.get("CLIENTE", "Hidrandina S.A.")
    CONTRATO = os.environ.get("CONTRATO", "")

    # Línea base y metas de los indicadores (Tabla 14 del informe).
    # El informe dejó los valores medidos por consignar, por eso no se fija
    # ninguna cifra en el código: se cargan desde el entorno cuando existan.
    LINEA_BASE = {
        "IND-01": _float_o_none("LB_IND01_HORAS"),
        "IND-03": _float_o_none("LB_IND03_PCT"),
        "IND-04": _float_o_none("LB_IND04_OBS"),
        "IND-06": _float_o_none("LB_IND06_PCT"),
    }
    META_IND01_HORAS = _float_o_none("META_IND01_HORAS")

    ITEMS_POR_PAGINA = 20
