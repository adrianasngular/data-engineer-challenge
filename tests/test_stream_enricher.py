"""Tests del enricher: versiones de ticket, tombstones, producto pendiente, región del día y rechazos."""
import json
from datetime import date
from decimal import Decimal

import pytest

from retail.stream.enricher import COMPLETE, PRODUCT_PENDING, Enricher
from retail.stream.reference import ProductCatalog, Store
from retail.stream.rules import RejectedMessage


class FakeReference:
    """Tiendas y tipos de cambio fijos, sin red."""

    def store(self, code, day):
        if code == "MX-MEX-001":
            return Store(code, "MX", "MXN", "America/Mexico_City", "LATAM-MX")
        if code == "ES-BCN-001":
            return Store(code, "ES", "EUR", "Europe/Madrid",
                         "IBERIA-NORTE" if day < date(2026, 10, 19) else "IBERIA-ESTE")
        return None

    def units_per_eur(self, currency, day):
        return {"EUR": Decimal(1), "MXN": Decimal("19.5391")}.get(currency)


def catalog_event(sku, seq, changed_at, family, price):
    return json.dumps({"sku": sku, "seq": seq, "op": "U", "changed_at": changed_at,
                       "after": {"model_code": "M-" + sku, "family": family, "list_price_eur": price}})


def make_enricher():
    cat = ProductCatalog()
    cat.apply(catalog_event("A", 1, "2026-10-01T00:00:00Z", "CHAQUETAS", "122.95"))
    return Enricher(cat, FakeReference())


def ticket(version=1, exported_at="2026-10-25T03:00:00Z", lines=None, **changes):
    doc = {"ticket_id": "T", "version": version, "exported_at": exported_at, "store_code": "MX-MEX-001",
           "ts": "2026-10-25T02:00:00Z", "currency": "MXN", "channel": "STORE",
           "lines": lines or [{"line_no": 1, "sku": "A", "qty": 2, "net_amount": 645.69},
                              {"line_no": 2, "sku": "A", "qty": -1, "net_amount": -50.00}]}
    doc.update(changes)
    return json.dumps(doc)


def by_key(out):
    return {m.key: m.value for m in out}


def test_ticket_nuevo_publica_una_linea_enriquecida_por_cada_linea():
    out = by_key(make_enricher().on_ticket(ticket()))
    sale, ret = out["T-1"], out["T-2"]
    assert sale["business_date"] == "2026-10-24"        # 02:00 UTC del 25 = 20:00 del 24 en México
    assert sale["region"] == "LATAM-MX"
    assert sale["net_amount_eur"] == 33.05
    assert (sale["family"], sale["list_price_eur"], sale["enrichment_status"]) == ("CHAQUETAS", 122.95, COMPLETE)
    assert (ret["line_type"], ret["quantity"], ret["net_amount_local"]) == ("RETURN", 1, 50.0)


def test_reenvio_y_version_antigua_tardia_no_publican_nada():
    enr = make_enricher()
    enr.on_ticket(ticket())
    assert enr.on_ticket(ticket()) == []                                         # reenvío idéntico
    enr.on_ticket(ticket(version=2, exported_at="2026-10-25T04:00:00Z"))
    assert enr.on_ticket(ticket(version=1, exported_at="2026-10-25T05:00:00Z")) == []   # v1 tardía


def test_version_nueva_que_anula_una_linea_publica_tombstone():
    enr = make_enricher()
    enr.on_ticket(ticket())
    v2_lines = [{"line_no": 1, "sku": "A", "qty": 2, "net_amount": 645.69},
                {"line_no": 2, "sku": "A", "qty": 0, "net_amount": 0}]
    out = by_key(enr.on_ticket(ticket(version=2, exported_at="2026-10-25T04:00:00Z", lines=v2_lines)))
    assert out["T-2"] is None                    # tombstone
    assert out["T-1"]["quantity"] == 2


def test_producto_pendiente_se_republica_cuando_llega_al_catalogo():
    enr = make_enricher()
    out = by_key(enr.on_ticket(ticket(lines=[{"line_no": 1, "sku": "B", "qty": 1, "net_amount": 100}])))
    assert out["T-1"]["enrichment_status"] == PRODUCT_PENDING
    republished = by_key(enr.on_catalog(catalog_event("B", 1, "2026-10-01T00:00:00Z", "VESTIDOS", "49.95")))
    assert republished["T-1"]["family"] == "VESTIDOS"
    assert republished["T-1"]["enrichment_status"] == COMPLETE


def test_cambio_de_catalogo_fuera_de_orden_corrige_lineas_ya_publicadas():
    enr = make_enricher()
    enr.on_ticket(ticket())                       # venta del 24-oct publicada con 122,95
    # Llega tarde una rebaja con fecha 19-oct: la venta del 24 debe pasar a 86,95
    out = by_key(enr.on_catalog(catalog_event("A", 2, "2026-10-19T06:00:00Z", "CHAQUETAS", "86.95")))
    assert out["T-1"]["list_price_eur"] == 86.95


@pytest.mark.parametrize("ts, region", [
    ("2026-10-18T21:30:00Z", "IBERIA-NORTE"),     # 23:30 del 18 en Madrid
    ("2026-10-18T22:30:00Z", "IBERIA-ESTE"),      # 00:30 del 19 en Madrid: ya es la región nueva
])
def test_region_vigente_el_dia_de_negocio(ts, region):
    out = by_key(make_enricher().on_ticket(ticket(store_code="ES-BCN-001", currency="EUR", ts=ts)))
    assert out["T-1"]["region"] == region


def test_tienda_desconocida_se_rechaza_sin_cambiar_el_estado():
    enr = make_enricher()
    with pytest.raises(RejectedMessage) as error:
        enr.on_ticket(ticket(store_code="XX-TST-999"))
    assert error.value.reason == "UNKNOWN_STORE"
    assert enr.tracked_lines == 0