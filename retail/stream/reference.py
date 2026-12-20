"""Datos de referencia para enriquecer en tiempo real.

- Catálogo: se construye en memoria leyendo el topic catalog.products (CDC). Guarda TODAS las versiones de
  cada SKU para poder responder "¿cómo era este producto en el instante de la venta?", igual que el SCD2 de
  silver (PRODUCT_VERSIONS).
- Tiendas y tipos de cambio: se piden a la API del origen y se guardan en caché, porque cambian como mucho
  una vez al día. Así casi todos los tickets se enriquecen sin ninguna llamada de red.
"""
import bisect
import json
import time
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from retail.source_api import NotPublished, SourceClient
from retail.stream.rules import parse_decimal, parse_utc

RETRY_AFTER_S = 60      # si algo aún no está publicado, se vuelve a preguntar pasado este tiempo
FX_WINDOW_DAYS = 14     # al pedir tipos de cambio, se traen las dos últimas semanas


@dataclass(frozen=True)
class Store:
    store_code: str
    country_code: str
    currency: str
    timezone: str
    region: str


@dataclass(frozen=True)
class Product:
    sku: str
    model_code: str
    family: str
    list_price_eur: Decimal
    deleted: bool


class ProductCatalog:
    """Historia de cada SKU, ordenada por changed_at (no por orden de llegada)."""

    def __init__(self):
        self._versions = {}   # sku -> lista ordenada de (changed_at, seq, Product)
        self._seen = set()    # (sku, seq) ya aplicados: los reenvíos se ignoran

    def __len__(self):
        return len(self._versions)

    def apply(self, raw):
        """Aplica un evento de catálogo. Devuelve el SKU si ha cambiado su historia, o None si no aporta nada."""
        try:
            ev = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(ev, dict) or not ev.get("sku") or not ev.get("changed_at"):
            return None

        sku, seq = str(ev["sku"]), int(ev.get("seq") or 0)
        if (sku, seq) in self._seen:          # evento reenviado (mismo seq)
            return None
        self._seen.add((sku, seq))

        changed_at = parse_utc(ev["changed_at"])
        versions = self._versions.setdefault(sku, [])
        # Posición según changed_at: así da igual que los eventos lleguen fuera de orden
        pos = bisect.bisect_right([(v[0], v[1]) for v in versions], (changed_at, seq))

        after = ev.get("after")
        if after:
            product = Product(sku, after.get("model_code"), after.get("family"),
                              parse_decimal(after.get("list_price_eur")), deleted=False)
        else:
            # Baja sin 'after': conserva los últimos atributos conocidos
            prev = versions[pos - 1][2] if pos > 0 else None
            product = Product(sku, prev.model_code if prev else None, prev.family if prev else None,
                              prev.list_price_eur if prev else None, deleted=True)

        versions.insert(pos, (changed_at, seq, product))
        return sku

    def at(self, sku, ts):
        """La versión vigente en el instante ts. Si la venta es anterior al alta, la primera versión
        (como en silver, donde la primera versión se extiende hasta 1900-01-01)."""
        versions = self._versions.get(sku)
        if not versions:
            return None
        i = bisect.bisect_right([v[0] for v in versions], ts) - 1
        return versions[max(i, 0)][2]


class SourceReference:
    """Tiendas y tipos de cambio desde la API del origen, con caché en memoria."""

    def __init__(self, client=None):
        self.client = client or SourceClient()
        self._snapshots = {}    # fecha -> {store_code: Store}
        self._missing = {}      # fecha -> momento en que la API dijo 404 (aún no publicada)
        self._fx = {}           # moneda -> lista ordenada de (fecha, unidades por 1 EUR)
        self._fx_checked = {}   # fecha -> momento en que se pidieron los tipos para esa fecha

    # ---------------------------------------------------------------- tiendas
    def _snapshot(self, day):
        if day in self._snapshots:
            return self._snapshots[day]
        asked = self._missing.get(day)
        if asked and time.monotonic() - asked < RETRY_AFTER_S:
            return None
        try:
            body = self.client.store_snapshot(day)
        except NotPublished:
            self._missing[day] = time.monotonic()
            return None
        snap = {s["store_code"]: Store(s["store_code"], s["country_code"], s["currency"],
                                       s["timezone"], s["region"])
                for s in body["stores"]}
        self._snapshots[day] = snap
        self._missing.pop(day, None)
        return snap

    def store(self, store_code, day):
        """La tienda tal como era ese día (su región de ese día). Si la foto de ese día aún no se ha
        publicado, la más reciente anterior. None si la tienda no existe (p. ej. XX-TST-999)."""
        for back in range(8):
            snap = self._snapshot(day - timedelta(days=back))
            if snap and store_code in snap:
                return snap[store_code]
        return None

    # ---------------------------------------------------------------- tipos de cambio
    def _load_fx(self, day):
        try:
            items = self.client.fx_rates(day - timedelta(days=FX_WINDOW_DAYS), day)
        except NotPublished:
            items = []
        for item in items:
            d = date.fromisoformat(item["date"])
            for currency, value in item["rates"].items():
                series = self._fx.setdefault(currency.upper(), [])
                if all(existing != d for existing, _ in series):
                    bisect.insort(series, (d, parse_decimal(value)))
        self._fx_checked[day] = time.monotonic()

    def _rate(self, currency, day):
        series = self._fx.get(currency, [])
        i = bisect.bisect_right([d for d, _ in series], day) - 1
        return series[i][1] if i >= 0 else None

    def units_per_eur(self, currency, day):
        """Unidades de la moneda por 1 EUR: el último tipo publicado en o antes del día de negocio."""
        currency = currency.upper()
        if currency == "EUR":
            return Decimal(1)
        checked = self._fx_checked.get(day)
        has_exact_day = any(d == day for d, _ in self._fx.get(currency, []))
        if checked is None or (not has_exact_day and time.monotonic() - checked > RETRY_AFTER_S):
            self._load_fx(day)
        return self._rate(currency, day)