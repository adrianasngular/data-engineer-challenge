"""Reglas de negocio puras (sin Kafka ni red) para convertir tickets del TPV nuevo en líneas de venta.

Son las mismas reglas que aplica la capa silver en SQL (sql/transform/50 y 60), escritas en Python
para el procesamiento en tiempo real. Al ser funciones puras se pueden probar con tests unitarios.
"""
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

CENT = Decimal("0.01")


class RejectedMessage(Exception):
    """El mensaje no se puede interpretar (JSON roto, faltan campos...). `reason` es un código corto."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class IgnoredMessage(Exception):
    """Mensaje válido pero sin información de negocio (los HEARTBEAT)."""


@dataclass(frozen=True)
class TicketLine:
    line_no: int
    sku: str
    qty: int
    net_amount: Decimal


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    version: int
    exported_at: str
    store_code: str
    ts_utc: datetime
    currency: str
    channel: str
    lines: tuple


def parse_decimal(value):
    """Número o texto ("12.95", "12,95", 12.95) a Decimal. None si no es un número.
    La v3 del TPV envía los importes como texto."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        return Decimal(repr(value))
    text = str(value).strip().replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def money(value):
    """Redondeo a céntimos, como ROUND(x, 2) en Snowflake."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_utc(text):
    dt = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso_utc(dt):
    """2026-10-05T10:15:00Z"""
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def business_date(ts_utc, tz_name):
    """Día de negocio = fecha local de la tienda."""
    return ts_utc.astimezone(ZoneInfo(tz_name)).date()


def line_type(qty):
    """Cantidad negativa = devolución."""
    return "RETURN" if qty < 0 else "SALE"


def to_eur(amount_local, units_per_eur):
    """Los tipos de cambio vienen como unidades de moneda por 1 EUR: hay que dividir."""
    return money(amount_local / units_per_eur)


def parse_ticket(raw):
    """Lee un mensaje de pos-a.tickets tolerando las tres versiones de esquema.

    - v1 no trae `channel`: se asume STORE.
    - v3 envía cantidades e importes como texto.
    Lanza IgnoredMessage (HEARTBEAT) o RejectedMessage (lo que no se puede interpretar).
    """
    if raw is None:
        raise RejectedMessage("EMPTY_VALUE")
    try:
        doc = json.loads(raw)
    except (TypeError, ValueError):
        raise RejectedMessage("INVALID_JSON") from None
    if not isinstance(doc, dict):
        raise RejectedMessage("NOT_AN_OBJECT")
    if doc.get("type") == "HEARTBEAT":
        raise IgnoredMessage("HEARTBEAT")

    missing = [k for k in ("ticket_id", "store_code", "ts", "lines") if not doc.get(k)]
    if missing:
        raise RejectedMessage("MISSING_FIELDS", ",".join(missing))

    try:
        ts = parse_utc(doc["ts"])
    except ValueError:
        raise RejectedMessage("INVALID_TS", str(doc["ts"])) from None

    lines = []
    for ln in doc["lines"]:
        qty = parse_decimal(ln.get("qty"))
        net = parse_decimal(ln.get("net_amount"))
        if qty is None or net is None or ln.get("line_no") is None or not ln.get("sku"):
            raise RejectedMessage("INVALID_LINE", json.dumps(ln)[:200])
        lines.append(TicketLine(int(ln["line_no"]), str(ln["sku"]), int(qty), net))

    return Ticket(
        ticket_id=str(doc["ticket_id"]),
        version=int(doc.get("version") or 1),
        exported_at=str(doc.get("exported_at") or ""),
        store_code=str(doc["store_code"]),
        ts_utc=ts,
        currency=str(doc.get("currency") or "").upper(),
        channel=str(doc.get("channel") or "STORE").upper(),
        lines=tuple(lines),
    )