"""Convierte tickets de pos-a.tickets en mensajes de sales.enriched.

Lógica pura (sin Kafka): recibe mensajes y devuelve los mensajes a publicar. Así se puede probar con
tests sin nada arrancado, y el adaptador de Kafka (runner.py) queda pequeño.

sales.enriched funciona como una tabla clave -> valor (clave TICKET_ID-LINE_NO, vale el último mensaje):
- Una versión nueva del ticket vuelve a publicar sus líneas; las que desaparecen o pasan a qty = 0 se
  borran con un tombstone (valor vacío). Reenvíos y versiones antiguas que llegan tarde se ignoran.
- Producto en el instante de la venta. Si el SKU aún no está en el catálogo, se publica con
  enrichment_status = PRODUCT_PENDING y se vuelve a publicar completo cuando llega el producto.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from retail.stream.rules import (RejectedMessage, business_date, iso_utc, line_type, money, parse_ticket,
                                 parse_utc, to_eur)

COMPLETE, PRODUCT_PENDING = "COMPLETE", "PRODUCT_PENDING"


@dataclass(frozen=True)
class OutMessage:
    key: str
    value: dict | None   # None = tombstone (la línea ya no existe)


@dataclass
class Stats:
    tickets: int = 0
    duplicates: int = 0
    lines: int = 0
    tombstones: int = 0
    republished: int = 0


class Enricher:
    def __init__(self, catalog, reference, now=None):
        self.catalog = catalog
        self.reference = reference
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.stats = Stats()
        self._tickets = {}   # ticket_id -> (version, exported_at, claves publicadas)
        self._lines = {}     # clave -> último mensaje publicado
        self._by_sku = {}    # sku -> claves publicadas con ese sku

    # ------------------------------------------------------------------ tickets
    def on_ticket(self, raw):
        """Procesa un mensaje del TPV y devuelve los mensajes a publicar.
        Lanza IgnoredMessage (HEARTBEAT) o RejectedMessage (mensaje que no se puede procesar)."""
        ticket = parse_ticket(raw)
        previous = self._tickets.get(ticket.ticket_id)
        # Igual que en silver: manda la versión más alta y, a igualdad, la exportación más reciente
        if previous and (ticket.version, ticket.exported_at) <= previous[:2]:
            self.stats.duplicates += 1
            return []

        messages = self._enrich(ticket)   # si lanza RejectedMessage, el estado no cambia
        out = []
        if previous:
            for key in sorted(previous[2] - set(messages)):
                self._forget(key)
                out.append(OutMessage(key, None))
                self.stats.tombstones += 1
        for key, message in messages.items():
            self._remember(key, message)
            out.append(OutMessage(key, message))

        self._tickets[ticket.ticket_id] = (ticket.version, ticket.exported_at, set(messages))
        self.stats.tickets += 1
        self.stats.lines += len(messages)
        return out

    def _enrich(self, t):
        # La zona horaria sale de la foto del día UTC. Si la tienda aún no estaba (abre ese día y vende a
        # primera hora, que en UTC todavía es el día anterior), se mira la foto del día siguiente.
        utc_day = t.ts_utc.date()
        probe = (self.reference.store(t.store_code, utc_day)
                 or self.reference.store(t.store_code, utc_day + timedelta(days=1)))
        if probe is None:
            raise RejectedMessage("UNKNOWN_STORE", t.store_code)

        bdate = business_date(t.ts_utc, probe.timezone)
        store = self.reference.store(t.store_code, bdate) or probe   # región vigente ESE día
        currency = t.currency or store.currency
        rate = self.reference.units_per_eur(currency, bdate)
        if rate is None:
            raise RejectedMessage("FX_UNAVAILABLE", f"{currency} {bdate}")

        processed_at = iso_utc(self.now())
        messages = {}
        for ln in t.lines:
            if ln.qty == 0:          # línea anulada: no es venta ni devolución
                continue
            amount = money(abs(ln.net_amount))
            message = {
                "ticket_id": t.ticket_id,
                "line_no": ln.line_no,
                "line_type": line_type(ln.qty),
                "business_date": bdate.isoformat(),
                "store_code": t.store_code,
                "region": store.region,
                "sku": ln.sku,
                "family": None,
                "list_price_eur": None,
                "channel": t.channel,
                "quantity": abs(ln.qty),
                "net_amount_local": float(amount),
                "currency": currency,
                "net_amount_eur": float(to_eur(amount, rate)),
                "event_ts": iso_utc(t.ts_utc),
                # campos extra (el contrato los permite)
                "country_code": store.country_code,
                "model_code": None,
                "fx_units_per_eur": float(rate),
                "ticket_version": t.version,
                "enrichment_status": None,
                "processed_at": processed_at,
            }
            self._apply_product(message)
            messages[f"{t.ticket_id}-{ln.line_no}"] = message
        return messages

    def _apply_product(self, message):
        """Rellena los campos del producto vigente en el instante de la venta. True si han cambiado."""
        before = (message["family"], message["list_price_eur"], message["model_code"],
                  message["enrichment_status"])
        p = self.catalog.at(message["sku"], parse_utc(message["event_ts"]))
        if p is None:
            message.update(family="UNKNOWN", list_price_eur=0.0, model_code=None,
                           enrichment_status=PRODUCT_PENDING)
        else:
            price = float(p.list_price_eur) if p.list_price_eur is not None else 0.0
            message.update(family=p.family, list_price_eur=price, model_code=p.model_code,
                           enrichment_status=COMPLETE)
        after = (message["family"], message["list_price_eur"], message["model_code"],
                 message["enrichment_status"])
        return before != after

    def _remember(self, key, message):
        old = self._lines.get(key)
        if old is not None and old["sku"] != message["sku"]:
            self._by_sku.get(old["sku"], set()).discard(key)
        self._lines[key] = message
        self._by_sku.setdefault(message["sku"], set()).add(key)

    def _forget(self, key):
        old = self._lines.pop(key, None)
        if old is not None:
            self._by_sku.get(old["sku"], set()).discard(key)

    # ------------------------------------------------------------------ catálogo
    def on_catalog(self, raw):
        """Aplica un evento de catálogo y devuelve las líneas ya publicadas cuyo producto ha cambiado."""
        sku = self.catalog.apply(raw)
        if sku is None:
            return []
        out = []
        for key in sorted(self._by_sku.get(sku, ())):
            message = self._lines[key]
            if self._apply_product(message):
                message["processed_at"] = iso_utc(self.now())
                out.append(OutMessage(key, message))
        self.stats.republished += len(out)
        return out

    @property
    def tracked_lines(self):
        return len(self._lines)