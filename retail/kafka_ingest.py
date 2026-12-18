"""Ingesta batch de Kafka a bronze: lee desde el último offset guardado hasta el final actual del topic."""
import gzip
import json
import os
import tempfile
from pathlib import Path

from confluent_kafka import Consumer, TopicPartition

TOPICS = ["catalog.products", "pos-a.tickets"]
BATCH_SIZE = 50_000          # mensajes por fichero


def to_text(raw):
    """Bytes -> texto. Si hay bytes que no son texto válido, se sustituyen en vez de fallar."""
    return None if raw is None else raw.decode("utf-8", errors="replace")


def stored_offsets(conn, topic):
    cur = conn.cursor()
    cur.execute("SELECT PARTITION_ID, NEXT_OFFSET FROM OPS.KAFKA_OFFSETS WHERE TOPIC = %s", (topic,))
    return {int(partition): int(offset) for partition, offset in cur.fetchall()}


def save_offset(conn, topic, partition, next_offset):
    conn.cursor().execute("""
        MERGE INTO OPS.KAFKA_OFFSETS t
        USING (SELECT %s AS TOPIC, %s AS PARTITION_ID, %s AS NEXT_OFFSET) s
        ON t.TOPIC = s.TOPIC AND t.PARTITION_ID = s.PARTITION_ID
        WHEN MATCHED THEN UPDATE SET NEXT_OFFSET = s.NEXT_OFFSET, UPDATED_AT = CURRENT_TIMESTAMP()
        WHEN NOT MATCHED THEN INSERT (TOPIC, PARTITION_ID, NEXT_OFFSET) VALUES (s.TOPIC, s.PARTITION_ID, s.NEXT_OFFSET)
    """, (topic, partition, next_offset))


def load_batch(conn, topic, partition, messages):
    """Escribe el lote en un fichero NDJSON, lo sube al stage y lo carga en BRONZE.KAFKA_MESSAGES."""
    first, last = messages[0]["offset"], messages[-1]["offset"]
    name = f"{topic}__p{partition}__{first:012d}-{last:012d}.json.gz"
    path = Path(tempfile.mkdtemp()) / name
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for message in messages:
            f.write(json.dumps(message) + "\n")

    cur = conn.cursor()
    cur.execute(f"PUT 'file://{path}' @BRONZE.LANDING/kafka/ AUTO_COMPRESS=FALSE OVERWRITE=FALSE")
    cur.execute(f"""
        COPY INTO BRONZE.KAFKA_MESSAGES (TOPIC, PARTITION_ID, OFFSET_ID, MSG_KEY, MSG_HEADERS, RAW_VALUE, _LOADED_AT)
        FROM (
            SELECT $1:topic::STRING, $1:partition::NUMBER, $1:offset::NUMBER, $1:key::STRING,
                   $1:headers, $1:value::STRING, METADATA$START_SCAN_TIME::TIMESTAMP_NTZ
            FROM @BRONZE.LANDING/kafka/
        )
        FILES = ('{name}')
        FILE_FORMAT = (FORMAT_NAME = 'BRONZE.FF_NDJSON')
    """)
    path.unlink()


def ingest_topic(conn, topic):
    consumer = Consumer({
        "bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"),
        "group.id": "bronze-loader",
        "enable.auto.commit": False,
        "broker.address.family": "v4",
    })
    total = 0
    try:
        partitions = consumer.list_topics(topic, timeout=15).topics[topic].partitions
        stored = stored_offsets(conn, topic)
        for partition in sorted(partitions):
            low, high = consumer.get_watermark_offsets(TopicPartition(topic, partition), timeout=15)
            start = max(stored.get(partition, low), low)
            if start >= high:
                continue                                   # nada nuevo en esta partición
            consumer.assign([TopicPartition(topic, partition, start)])

            batch, position = [], start
            while position < high:
                msg = consumer.poll(5.0)
                if msg is None:
                    break                                  # no llega nada: lo que falte, en la próxima ejecución
                if msg.error():
                    continue
                batch.append({
                    "topic": topic,
                    "partition": partition,
                    "offset": msg.offset(),
                    "key": to_text(msg.key()),
                    "headers": {k: to_text(v) for k, v in (msg.headers() or [])},
                    "value": to_text(msg.value()),
                })
                position = msg.offset() + 1
                if len(batch) >= BATCH_SIZE:
                    load_batch(conn, topic, partition, batch)
                    save_offset(conn, topic, partition, position)
                    total += len(batch)
                    batch = []
            if batch:
                load_batch(conn, topic, partition, batch)
                save_offset(conn, topic, partition, position)
                total += len(batch)
            print(f"  {topic}[{partition}]: offsets {start} a {position - 1}")
    finally:
        consumer.close()
    return total


def ingest_kafka(conn):
    for topic in TOPICS:
        total = ingest_topic(conn, topic)
        print(f"  {topic}: {total} mensajes nuevos")