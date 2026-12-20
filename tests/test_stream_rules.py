"""Tests de las reglas puras del stream: lectura de tickets, día de negocio, tipo de línea y conversión a EUR."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from retail.stream.rules import (IgnoredMessage, RejectedMessage, business_date, line_type, parse_ticket,
                                 to_eur)


def ticket_json(**changes):
    doc = {"ticket_id": "T1", "version": 2, "exported_at": "2026-10-05T10:00:00Z", "store_code": "ES-MAD-001",
           "ts": "2026-10-05T09:30:00Z", "currency": "EUR", "channel": "ONLINE",
           "lines": [{"line_no": 1, "sku": "A", "qty": 1, "net_amount": 29.95}]}
    doc.update(changes)
    return json.dumps(doc)


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def test_v1_sin_channel_ni_version_se_asume_store_y_version_1():
    doc = json.loads(ticket_json())
    del doc["channel"], doc["version"]
    t = parse_ticket(json.dumps(doc))
    assert t.channel == "STORE"
    assert t.version == 1


def test_v3_cantidades_e_importes_como_texto():
    t = parse_ticket(ticket_json(lines=[{"line_no": 1, "sku": "A", "qty": "2", "net_amount": "59.90"}]))
    assert t.lines[0].qty == 2
    assert t.lines[0].net_amount == Decimal("59.90")


def test_heartbeat_se_ignora():
    with pytest.raises(IgnoredMessage):
        parse_ticket('{"type": "HEARTBEAT"}')


@pytest.mark.parametrize("raw, reason", [
    ('{"ticket_id": "T9", "lin', "INVALID_JSON"),          # JSON truncado
    ("<html>502 Bad Gateway</html>", "INVALID_JSON"),      # HTML de error
    ("PING", "INVALID_JSON"),
    (b"\xff\xfe\x00basura", "INVALID_JSON"),               # bytes basura
    ('{"ticket_id": "T9"}', "MISSING_FIELDS"),
    (None, "EMPTY_VALUE"),
])
def test_mensajes_venenosos_se_rechazan(raw, reason):
    with pytest.raises(RejectedMessage) as error:
        parse_ticket(raw)
    assert error.value.reason == reason


def test_dia_de_negocio_es_la_fecha_local_de_la_tienda():
    # 03:30 UTC del día 2 = 21:30 del día 1 en Ciudad de México
    assert business_date(utc("2026-10-02T03:30:00"), "America/Mexico_City") == date(2026, 10, 1)
    # 23:30 UTC del día 1 = 01:30 del día 2 en Madrid (horario de verano, UTC+2)
    assert business_date(utc("2026-10-01T23:30:00"), "Europe/Madrid") == date(2026, 10, 2)


def test_el_signo_de_la_cantidad_decide_venta_o_devolucion():
    assert line_type(2) == "SALE"
    assert line_type(-1) == "RETURN"


def test_conversion_a_euros_divide_por_el_tipo_y_redondea_a_centimos():
    # El mismo caso que comprobamos en gold: 645,69 MXN al tipo del jueves 22-oct
    assert to_eur(Decimal("645.69"), Decimal("19.5391")) == Decimal("33.05")