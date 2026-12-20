"""Procesamiento de eventos en tiempo real: pos-a.tickets -> sales.enriched.

Uso:  python -m retail.stream   (o make stream, en segundo plano)

- Al arrancar lee catalog.products entero (historia de productos en memoria) y, si ya se había ejecutado
  antes, vuelve a leer los tickets ya procesados SIN publicarlos para reconstruir el estado.
- Después procesa cada ticket en cuanto llega y publica sus líneas enriquecidas.
- At-least-once: el offset de pos-a.tickets se confirma solo cuando Kafka ha confirmado lo publicado.
  Un reinicio puede repetir mensajes, pero como vale el último por clave, el resultado no cambia.
- SIGTERM (make stop) o Ctrl+C: termina el lote, publica lo pendiente, confirma el offset y sale.
"""
import json
import logging
import os
import signal
import time

from confluent_kafka import OFFSET_BEGINNING, Consumer, Producer, TopicPartition
from dotenv import load_dotenv

from retail.stream.enricher import Enricher, Stats
from retail.stream.reference import ProductCatalog, SourceReference
from retail.stream.rules import IgnoredMessage, RejectedMessage

log = logging.getLogger("retail.stream")

TICKETS_TOPIC = "pos-a.tickets"
CATALOG_TOPIC = "catalog.products"
OUTPUT_TOPIC = "sales.enriched"
GROUP_ID = "sales-enricher"
COMMIT_EVERY_S = 0.5
STATS_EVERY_S = 30


class StreamRunner:
    def __init__(self):
        load_dotenv()
        bootstrap = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")
        common = {"bootstrap.servers": bootstrap, "broker.address.family": "v4"}
        self.producer = Producer({**common, "acks": "all", "enable.idempotence": True, "linger.ms": 20})
        self.catalog_consumer = Consumer({**common, "group.id": f"{GROUP_ID}-catalog",
                                          "enable.auto.commit": False})
        self.tickets_consumer = Consumer({**common, "group.id": GROUP_ID, "enable.auto.commit": False})
        self.enricher = Enricher(ProductCatalog(), SourceReference())
        self.running = True
        self.rejected = {}   # motivo -> cuántos
        self.ignored = 0
        self.max_latency_ms = 0   # latencia máxima desde las últimas estadísticas
        log.info("Kafka en %s", bootstrap)

    def stop(self, *_):
        log.info("Señal de parada recibida; terminando el lote actual...")
        self.running = False

    # ------------------------------------------------------------------ utilidades
    def _partitions(self, consumer, topic):
        """Particiones de un topic (espera a que exista)."""
        while self.running:
            meta = consumer.list_topics(topic, timeout=10).topics.get(topic)
            if meta is not None and meta.error is None and meta.partitions:
                return sorted(meta.partitions)
            log.info("Esperando a que exista el topic %s...", topic)
            time.sleep(2)
        return []

    def _publish(self, messages):
        for m in messages:
            value = None if m.value is None else json.dumps(m.value, ensure_ascii=False).encode("utf-8")
            while True:
                try:
                    self.producer.produce(OUTPUT_TOPIC, key=m.key.encode("utf-8"), value=value)
                    break
                except BufferError:          # cola interna llena: se le deja enviar y se reintenta
                    self.producer.poll(0.1)
        self.producer.poll(0)

    def _handle_ticket(self, msg, publish):
        delay = 1
        while self.running:
            try:
                out = self.enricher.on_ticket(msg.value())
            except IgnoredMessage:
                if publish:
                    self.ignored += 1
                return
            except RejectedMessage as e:
                if publish:
                    self.rejected[e.reason] = self.rejected.get(e.reason, 0) + 1
                return
            except Exception as e:  # el origen HTTP no responde: no se pierde el evento, se reintenta
                log.warning("No se pudo enriquecer el ticket (%s); reintento en %ss", e, delay)
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            if publish:
                self._publish(out)
                _, arrived_ms = msg.timestamp()   # cuándo llegó el mensaje a Kafka
                if arrived_ms > 0:
                    latency = time.time() * 1000 - arrived_ms
                    self.max_latency_ms = max(self.max_latency_ms, latency)
            return

    def _drain_catalog(self, publish, timeout=0.0):
        """Aplica los eventos de catálogo pendientes. Devuelve cuántos ha leído."""
        n = 0
        while True:
            msgs = self.catalog_consumer.consume(num_messages=1000, timeout=timeout)
            if not msgs:
                return n
            for m in msgs:
                if m.error():
                    continue
                out = self.enricher.on_catalog(m.value())
                if publish and out:
                    self._publish(out)
                n += 1
            timeout = 0.0

    # ------------------------------------------------------------------ arranque
    def bootstrap(self):
        # 1) El catálogo completo, desde el principio
        parts = self._partitions(self.catalog_consumer, CATALOG_TOPIC)
        self.catalog_consumer.assign([TopicPartition(CATALOG_TOPIC, p, OFFSET_BEGINNING) for p in parts])
        total = sum(self.catalog_consumer.get_watermark_offsets(TopicPartition(CATALOG_TOPIC, p), timeout=10)[1]
                    for p in parts)
        loaded = 0
        while self.running and loaded < total:
            got = self._drain_catalog(publish=False, timeout=1.0)
            if not got:
                break
            loaded += got
        log.info("Catálogo cargado: %s eventos, %s SKUs", loaded, len(self.enricher.catalog))
        self.enricher.stats = Stats()   # las estadísticas cuentan solo lo publicado desde ahora

        # 2) Si ya se había ejecutado antes: reconstruir el estado hasta el offset confirmado, sin publicar
        parts = self._partitions(self.tickets_consumer, TICKETS_TOPIC)
        committed = self.tickets_consumer.committed([TopicPartition(TICKETS_TOPIC, p) for p in parts], timeout=10)
        resume = {tp.partition: tp.offset for tp in committed if tp.offset >= 0}
        if resume:
            self.tickets_consumer.assign([TopicPartition(TICKETS_TOPIC, p, OFFSET_BEGINNING) for p in resume])
            pending = dict(resume)
            while self.running and pending:
                msgs = self.tickets_consumer.consume(num_messages=2000, timeout=2.0)
                if not msgs:
                    break
                for m in msgs:
                    if m.error() or m.partition() not in pending:
                        continue
                    if m.offset() < pending[m.partition()]:
                        self._handle_ticket(m, publish=False)
                    if m.offset() + 1 >= pending[m.partition()]:
                        pending.pop(m.partition())
            log.info("Estado reconstruido: %s líneas publicadas anteriormente", self.enricher.tracked_lines)

        # 3) Seguir desde donde se quedó (o desde el principio la primera vez)
        self.tickets_consumer.assign([TopicPartition(TICKETS_TOPIC, p, resume.get(p, OFFSET_BEGINNING))
                                      for p in parts])

    # ------------------------------------------------------------------ bucle principal
    def run(self):
        self.bootstrap()
        log.info("Procesando %s -> %s", TICKETS_TOPIC, OUTPUT_TOPIC)
        positions = {}
        last_commit = last_stats = time.monotonic()
        while self.running:
            self._drain_catalog(publish=True)
            for m in self.tickets_consumer.consume(num_messages=500, timeout=0.2):
                if m.error():
                    log.warning("Error de consumo: %s", m.error())
                    continue
                self._handle_ticket(m, publish=True)
                positions[m.partition()] = m.offset() + 1
            now = time.monotonic()
            if positions and now - last_commit >= COMMIT_EVERY_S:
                self._commit(positions)
                positions = {}
                last_commit = now
            if now - last_stats >= STATS_EVERY_S:
                self._log_stats()
                last_stats = now

        if positions:
            self._commit(positions)
        self.producer.flush(30)
        self.tickets_consumer.close()
        self.catalog_consumer.close()
        self._log_stats()
        log.info("Procesamiento detenido")

    def _commit(self, positions):
        remaining = self.producer.flush(30)   # espera a que Kafka confirme todo lo publicado
        if remaining:
            log.error("%s mensajes sin confirmar por Kafka; no se confirma el offset", remaining)
            return
        self.tickets_consumer.commit(offsets=[TopicPartition(TICKETS_TOPIC, p, o) for p, o in positions.items()],
                                     asynchronous=False)

    def _log_stats(self):
        s = self.enricher.stats
        log.info("tickets=%s líneas=%s tombstones=%s republicadas=%s duplicados=%s ignorados=%s rechazados=%s "
                 "latencia_máx=%.1fs", s.tickets, s.lines, s.tombstones, s.republished, s.duplicates,
                 self.ignored, self.rejected, self.max_latency_ms / 1000)
        self.max_latency_ms = 0

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    runner = StreamRunner()
    signal.signal(signal.SIGTERM, runner.stop)
    signal.signal(signal.SIGINT, runner.stop)
    runner.run()