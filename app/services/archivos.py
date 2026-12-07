"""Almacén de archivos (DA-04): evidencias y documentos de seguridad en un
volumen; en la base de datos solo se guarda la ruta relativa y el hash."""
import hashlib
import io
import os
import uuid
from datetime import datetime

from flask import current_app
from PIL import ExifTags, Image, ImageOps
from werkzeug.utils import secure_filename

EXT_IMAGEN = {"jpg", "jpeg", "png", "webp"}
EXT_DOCUMENTO = {"pdf", "jpg", "jpeg", "png"}


class ArchivoInvalido(Exception):
    pass


def _ext(nombre):
    return nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""


def ruta_absoluta(ruta_relativa: str) -> str:
    base = os.path.realpath(current_app.config["UPLOAD_FOLDER"])
    ruta = os.path.realpath(os.path.join(base, ruta_relativa))
    if not ruta.startswith(base + os.sep):
        raise ArchivoInvalido("Ruta fuera del almacén")
    return ruta


def _fecha_exif(img):
    try:
        exif = img.getexif()
        sub = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
        valor = sub.get(36867) or exif.get(306)  # DateTimeOriginal o DateTime
        if valor:
            return datetime.strptime(str(valor), "%Y:%m:%d %H:%M:%S")
    except Exception:  # noqa: BLE001 - EXIF corrupto o inexistente
        return None
    return None


def guardar_foto(archivo, subcarpeta: str):
    """Comprime la fotografía (RNF-04), calcula su hash y la guarda.

    Devuelve (ruta_relativa, nombre_original, hash_sha256, tamaño, fecha_captura_exif).
    """
    nombre = secure_filename(archivo.filename or "foto.jpg") or "foto.jpg"
    if _ext(nombre) not in EXT_IMAGEN:
        raise ArchivoInvalido("Formato no admitido. Use JPG, PNG o WEBP.")
    datos = archivo.read()
    if not datos:
        raise ArchivoInvalido("El archivo está vacío.")
    try:
        img = Image.open(io.BytesIO(datos))
        fecha_exif = _fecha_exif(img)
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise ArchivoInvalido("El archivo no es una imagen válida.") from exc

    lado = current_app.config["FOTO_MAX_LADO_PX"]
    img.thumbnail((lado, lado))
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=current_app.config["FOTO_CALIDAD_JPEG"], optimize=True)
    contenido = salida.getvalue()
    # El hash se calcula sobre el original: impide reutilizar la misma foto en otra actividad.
    digest = hashlib.sha256(datos).hexdigest()

    relativa = os.path.join(subcarpeta, f"{digest[:16]}_{uuid.uuid4().hex[:6]}.jpg")
    destino = ruta_absoluta(relativa)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "wb") as fh:
        fh.write(contenido)
    return relativa, nombre, digest, len(contenido), fecha_exif


def guardar_documento(archivo, subcarpeta: str):
    nombre = secure_filename(archivo.filename or "documento.pdf") or "documento.pdf"
    ext = _ext(nombre)
    if ext not in EXT_DOCUMENTO:
        raise ArchivoInvalido("Formato no admitido. Use PDF, JPG o PNG.")
    datos = archivo.read()
    if not datos:
        raise ArchivoInvalido("El archivo está vacío.")
    if ext == "pdf" and not datos.startswith(b"%PDF"):
        raise ArchivoInvalido("El PDF no es válido.")
    relativa = os.path.join(subcarpeta, f"{uuid.uuid4().hex[:12]}.{ext}")
    destino = ruta_absoluta(relativa)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "wb") as fh:
        fh.write(datos)
    return relativa, nombre


def eliminar(ruta_relativa: str | None):
    if not ruta_relativa:
        return
    try:
        os.remove(ruta_absoluta(ruta_relativa))
    except (FileNotFoundError, ArchivoInvalido):
        pass
