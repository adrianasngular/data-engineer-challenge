import json
import uuid
from collections import Counter, defaultdict

from confluent_kafka import Consumer

consumer = Consumer({
    "bootstrap.servers": "127.0.0.1:19092",
    "group.id": f"exploracion-{uuid.uuid4()}",
    "auto.offset.reset": "earliest",
})
consumer.subscribe(["pos-a.tickets"])

by_ticket = defaultdict(list)   # ticket_id -> lista de todas las veces que ha llegado
amount_types = Counter()        # (versión de esquema, tipo de dato del importe)
qty_values = Counter()          # (tipo de ticket, cantidad)
channels = Counter()

empty_polls = 0
while empty_polls < 5:
    msg = consumer.poll(timeout=1.0)
    if msg is None:
        empty_polls += 1
        continue
    empty_polls = 0
    try:
        ticket = json.loads(msg.value())
    except ValueError:
        continue
    if "ticket_id" not in ticket:
        continue

    schema = dict(msg.headers() or []).get("schema-version", b"?").decode()
    by_ticket[ticket["ticket_id"]].append(ticket)
    channels[ticket.get("channel", "(sin channel)")] += 1
    for line in ticket["lines"]:
        amount_types[(schema, type(line["net_amount"]).__name__)] += 1
        qty_values[(ticket["ticket_type"], line["qty"])] += 1

consumer.close()

# 1. Tickets repetidos: ¿idénticos o distintos?
identical, different = 0, 0
example_identical, example_different = None, None
for ticket_id, copies in by_ticket.items():
    if len(copies) < 2:
        continue
    versions = [c["version"] for c in copies]
    if all(json.dumps(c["lines"], sort_keys=True) == json.dumps(copies[0]["lines"], sort_keys=True) for c in copies):
        identical += 1
        example_identical = example_identical or (ticket_id, versions)
    else:
        different += 1
        example_different = example_different or (ticket_id, copies)

print("1) TICKETS REPETIDOS")
print("   con las mismas líneas:", identical, "  ejemplo:", example_identical)
print("   con líneas distintas: ", different)
if example_different:
    ticket_id, copies = example_different
    print("   ejemplo:", ticket_id)
    for c in copies:
        print(f"      version={c['version']}  exported_at={c['exported_at']}  lineas={c['lines']}")

print("\n2) TIPO DE DATO DE net_amount POR VERSIÓN DE ESQUEMA")
for (schema, kind), n in sorted(amount_types.items()):
    print(f"   v{schema}: {kind:<6} {n}")

print("\n3) CANTIDADES POR TIPO DE TICKET (tipo, qty) -> nº de líneas")
for (ttype, qty), n in sorted(qty_values.items(), key=lambda x: str(x[0])):
    print(f"   {ttype:<7} qty={qty!r:<6} {n}")

print("\n4) CANALES:", dict(channels))