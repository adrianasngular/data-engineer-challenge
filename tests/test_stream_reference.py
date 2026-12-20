"""Tests de los datos de referencia: historia del catálogo y caché de tiendas y tipos de cambio."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

from retail.source_api import NotPublished
from retail.stream.reference import ProductCatalog, SourceReference


def event(seq, changed_at, op="U", **after):
    doc = {"sku": "S1", "seq": seq, "op": op, "changed_at": changed_at}
    if after:
        doc["after"] = {"model_code": "M1", **after}
    return json.dumps(doc)


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def build_catalog():
    """Alta, rebaja y baja de un SKU, llegando en desorden y con un reenvío."""
    cat = ProductCatalog()
    cat.apply(event(2, "2026-10-19T06:00:00Z", family="CHAQUETAS", list_price_eur="86.95"))   # rebaja, llega antes
    cat.apply(event(1, "2026-10-01T00:00:00Z", "I", family="CHAQUETAS", list_price_eur="122.95"))
    cat.apply(event(1, "2026-10-01T00:00:00Z", "I", family="CHAQUETAS", list_price_eur="122.95"))  # reenvío
    cat.apply(event(3, "2026-11-05T00:00:00Z", "D"))                                          # baja sin after
    return cat


def test_catalogo_ordena_por_changed_at_aunque_lleguen_en_desorden():
    cat = build_catalog()
    assert cat.at("S1", utc("2026-10-10T00:00:00")).list_price_eur == Decimal("122.95")
    assert cat.at("S1", utc("2026-10-20T00:00:00")).list_price_eur == Decimal("86.95")


def test_catalogo_ignora_reenvios():
    cat = ProductCatalog()
    assert cat.apply(event(1, "2026-10-01T00:00:00Z", "I", family="X", list_price_eur="1")) == "S1"
    assert cat.apply(event(1, "2026-10-01T00:00:00Z", "I", family="X", list_price_eur="1")) is None


def test_baja_sin_after_conserva_los_ultimos_atributos():
    p = build_catalog().at("S1", utc("2026-11-06T00:00:00"))
    assert p.deleted
    assert (p.family, p.list_price_eur) == ("CHAQUETAS", Decimal("86.95"))


def test_venta_anterior_al_alta_usa_la_primera_version():
    assert build_catalog().at("S1", utc("2026-09-15T00:00:00")).list_price_eur == Decimal("122.95")


def test_sku_desconocido_devuelve_none():
    assert build_catalog().at("NO-EXISTE", utc("2026-10-10T00:00:00")) is None


# ---------------------------------------------------------------- tiendas y tipos de cambio
def store(region):
    return {"store_code": "ES-BCN-001", "country_code": "ES", "currency": "EUR",
            "timezone": "Europe/Madrid", "region": region}


class FakeSourceClient:
    """Imita a SourceClient sin red: fotos de tiendas y tipos de cambio inventados."""

    def __init__(self):
        self.snapshot_calls = 0
        self.snapshots = {date(2026, 10, 18): [store("IBERIA-NORTE")],
                          date(2026, 10, 19): [store("IBERIA-ESTE")]}
        self.rates = [{"date": "2026-10-22", "base": "EUR", "rates": {"MXN": "19.5391"}},
                      {"date": "2026-10-26", "base": "EUR", "rates": {"MXN": "19.6000"}}]

    def store_snapshot(self, day):
        self.snapshot_calls += 1
        if day not in self.snapshots:
            raise NotPublished(str(day))
        return {"date": day.isoformat(), "stores": self.snapshots[day]}

    def fx_rates(self, start, end):
        return [r for r in self.rates if start.isoformat() <= r["date"] <= end.isoformat()]


def test_region_vigente_el_dia_de_la_venta():
    ref = SourceReference(FakeSourceClient())
    assert ref.store("ES-BCN-001", date(2026, 10, 18)).region == "IBERIA-NORTE"
    assert ref.store("ES-BCN-001", date(2026, 10, 19)).region == "IBERIA-ESTE"


def test_foto_aun_no_publicada_usa_la_ultima_anterior():
    ref = SourceReference(FakeSourceClient())
    assert ref.store("ES-BCN-001", date(2026, 10, 20)).region == "IBERIA-ESTE"


def test_tienda_desconocida_devuelve_none():
    assert SourceReference(FakeSourceClient()).store("XX-TST-999", date(2026, 10, 19)) is None


def test_las_fotos_se_guardan_en_cache():
    client = FakeSourceClient()
    ref = SourceReference(client)
    ref.store("ES-BCN-001", date(2026, 10, 19))
    calls = client.snapshot_calls
    for _ in range(100):
        ref.store("ES-BCN-001", date(2026, 10, 19))
    assert client.snapshot_calls == calls          # ni una llamada más a la API


def test_tipo_de_cambio_fin_de_semana_y_festivo_usa_el_ultimo_publicado():
    ref = SourceReference(FakeSourceClient())
    # Sábado 24: no hay tipo ni del 23 (festivo) ni del 24; vale el del jueves 22
    assert ref.units_per_eur("MXN", date(2026, 10, 24)) == Decimal("19.5391")
    assert ref.units_per_eur("EUR", date(2026, 10, 24)) == Decimal(1)