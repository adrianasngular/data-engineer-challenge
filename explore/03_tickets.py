import json
import uuid
from collections import Counter

from confluent_kafka import Consumer

consumer = Consumer({
    "bootstrap.servers": "localhost:19092",
    "group.id": f"exploracion-{uuid.uuid4()}",   # un nombre nuevo cada vez: así siempre lee desde el principio
    "auto.offset.reset": "earliest",
})
consumer.subscribe(["pos-a.tickets"])

total = 0
not_json = []                 # mensajes que no se pueden leer como JSON
schema_versions = Counter()   # cuántos mensajes de cada versión de formato
field_sets = Counter()        # qué combinaciones de campos aparecen
ticket_ids = Counter()        # cuántas veces llega cada ticket
stores = Counter()            # tickets por tienda

empty_polls = 0
while empty_polls < 5:        # si 5 veces seguidas no llega nada, damos por leído el topic
    msg = consumer.poll(timeout=1.0)
    if msg is None:
        empty_polls += 1
        continue
    empty_polls = 0
    total += 1

    headers = dict(msg.headers() or [])
    schema_versions[headers.get("schema-version", b"?").decode()] += 1

    try:
        ticket = json.loads(msg.value())
    except ValueError:
        not_json.append(msg.value()[:120])
        continue

    field_sets[tuple(sorted(ticket.keys()))] += 1
    if "ticket_id" in ticket:
        ticket_ids[ticket["ticket_id"]] += 1
    if "store_code" in ticket:
        stores[ticket["store_code"]] += 1

consumer.close()

print("Mensajes leídos:", total)
print("\nVersiones de esquema:", dict(schema_versions))
print("\nMensajes que NO son JSON válido:", len(not_json))
for raw in not_json:
    print("   ", raw)
print("\nCombinaciones de campos:")
for fields, n in field_sets.most_common():
    print(f"   {n:>7}  {fields}")
print("\nTickets distintos:", len(ticket_ids))
print("Tickets que llegan más de una vez:", sum(1 for n in ticket_ids.values() if n > 1))
print("\nTiendas que aparecen:", sorted(stores))