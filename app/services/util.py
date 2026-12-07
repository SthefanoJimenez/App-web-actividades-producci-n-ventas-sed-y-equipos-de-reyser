from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def periodo_actual():
    hoy = date.today()
    return f"{hoy.year:04d}-{hoy.month:02d}"


def validar_periodo(p: str | None) -> str:
    try:
        a, m = (p or "").split("-")
        a, m = int(a), int(m)
        if 2000 <= a <= 2100 and 1 <= m <= 12:
            return f"{a:04d}-{m:02d}"
    except ValueError:
        pass
    return periodo_actual()


def rango_periodo(p: str):
    a, m = map(int, p.split("-"))
    inicio = datetime(a, m, 1)
    fin = datetime(a + (m == 12), 1 if m == 12 else m + 1, 1)
    return inicio, fin


def periodo_texto(p: str):
    a, m = map(int, p.split("-"))
    return f"{MESES[m - 1].capitalize()} {a}"


def periodos_previos(p: str, n: int):
    a, m = map(int, p.split("-"))
    salida = []
    for _ in range(n):
        salida.append(f"{a:04d}-{m:02d}")
        m -= 1
        if m == 0:
            a, m = a - 1, 12
    return list(reversed(salida))


def a_decimal(valor, defecto=None):
    if valor in (None, ""):
        return defecto
    try:
        return Decimal(str(valor).replace(",", "."))
    except (InvalidOperation, ValueError):
        return defecto


def a_fecha(valor):
    if not valor:
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def a_fecha_hora(valor):
    if not valor:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(valor, fmt)
        except ValueError:
            continue
    return None


def a_int(valor, defecto=None):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return defecto
