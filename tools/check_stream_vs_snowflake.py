"""Compara el topic sales.enriched con GOLD.V_SALES_LINES (las líneas del TPV nuevo, pos-a).

Lee el topic entero, se queda con el último mensaje de cada clave (como cualquier consumidor del topic)
y compara campo a campo con la vista.

Uso (desde la raíz del proyecto):
    .venv/bin/python -m tools.check_stream_vs_snowflake
"""
import json
import os

from confluent_kafka import Consumer, TopicPartition
from dotenv import load_dotenv

from retail.snowflake_db import connect

TOPIC = "sales.enriched"
FIELDS = ["line_type", "business_date", "store_code", "region", "sku", "family", "list_price_eur",
          "channel", "quantity", "net_amount_local", "currency", "net_amount_eur"]
MONEY = {"list_price_eur", "net_amount_local", "net_amount_eur"}


def read_topic():
    """Devuelve {clave: último valor} del topic (None = tombstone) y cuántos mensajes ha leído."""
    load_dotenv()
    consumer = Consumer({"bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"),
                         "group.id": "check-stream", "enable.auto.commit": False,
                         "broker.address.family": "v4"})
    partitions = consumer.list_topics(TOPIC, timeout=10).topics[TOPIC].partitions
    ends, assign = {}, []
    for p in sorted(partitions):
        low, high = consumer.get_watermark_offsets(TopicPartition(TOPIC, p), timeout=10)
        if high > low:
            ends[p] = high
            assign.append(TopicPartition(TOPIC, p, low))
    consumer.assign(assign)

    latest, read = {}, 0
    while ends:
        msgs = consumer.consume(num_messages=5000, timeout=5)
        if not msgs:
            break
        for m in msgs:
            if m.error():
                continue
            read += 1
            latest[m.key().decode()] = None if m.value() is None else json.loads(m.value())
            if m.offset() + 1 >= ends.get(m.partition(), 0):
                ends.pop(m.partition(), None)
    consumer.close()
    return latest, read


def same(field, topic_value, view_value):
    if field in MONEY:
        if topic_value is None or view_value is None:
            return topic_value is None and view_value is None
        return abs(float(topic_value) - float(view_value)) <= 0.005
    if field == "quantity":
        return int(topic_value) == int(view_value)
    if field == "business_date":
        return topic_value == view_value.isoformat()
    return topic_value == view_value


def main():
    latest, read = read_topic()
    topic = {k: v for k, v in latest.items() if v is not None}
    print(f"Topic: {read} mensajes leídos, {len(latest)} claves, {len(topic)} líneas vivas "
          f"({len(latest) - len(topic)} borradas con tombstone)")

    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        SELECT TICKET_ID || '-' || LINE_NO, LINE_TYPE, BUSINESS_DATE, STORE_CODE, REGION, SKU, FAMILY,
               LIST_PRICE_EUR, CHANNEL, QUANTITY, NET_AMOUNT_LOCAL, CURRENCY, NET_AMOUNT_EUR
        FROM GOLD.V_SALES_LINES
        WHERE SOURCE_SYSTEM ILIKE 'pos%a'
    """)
    view = {row[0]: dict(zip(FIELDS, row[1:])) for row in cur.fetchall()}
    conn.close()
    print(f"Vista: {len(view)} líneas de pos-a")

    only_view = sorted(set(view) - set(topic))
    only_topic = sorted(set(topic) - set(view))
    print(f"\nSolo en la vista: {len(only_view)}   {only_view[:5]}")
    print(f"Solo en el topic: {len(only_topic)}   {only_topic[:5]}")

    differences = {f: [] for f in FIELDS}
    for key in set(view) & set(topic):
        for f in FIELDS:
            if not same(f, topic[key].get(f), view[key][f]):
                differences[f].append((key, topic[key].get(f), view[key][f]))

    print("\nDiferencias por campo (en las claves que están en los dos lados):")
    for f in FIELDS:
        examples = differences[f][:3]
        print(f"  {'OK   ' if not differences[f] else 'FALLO'} {f:17} {len(differences[f]):>6}   {examples}")

    total = len(only_view) + len(only_topic) + sum(len(v) for v in differences.values())
    print("\nTODO CUADRA: el topic coincide con la vista." if total == 0
          else f"\n{total} diferencias en total.")


if __name__ == "__main__":
    main()