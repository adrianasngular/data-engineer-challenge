import json
import uuid
from collections import Counter, defaultdict

from confluent_kafka import Consumer

consumer = Consumer({
    "bootstrap.servers": "127.0.0.1:19092",
    "group.id": f"exploracion-{uuid.uuid4()}",
    "auto.offset.reset": "earliest",
})
consumer.subscribe(["catalog.products"])

events = []
empty_polls = 0
while empty_polls < 5:
    msg = consumer.poll(timeout=1.0)
    if msg is None:
        empty_polls += 1
        continue
    empty_polls = 0
    try:
        events.append(json.loads(msg.value()))
    except ValueError:
        print("Mensaje no JSON:", msg.value()[:80])
consumer.close()

print("Eventos leídos:", len(events))

# 1. Tipos de operación
print("\n1) Operaciones:", dict(Counter(e["op"] for e in events)))
delete_example = next((e for e in events if e["op"] == "D"), None)
print("   Ejemplo de baja (D):", delete_example)

# 2. ¿Eventos repetidos? (mismo seq llegando varias veces)
seqs = Counter(e["seq"] for e in events)
print("\n2) Eventos con el mismo seq repetido:", sum(1 for n in seqs.values() if n > 1))

# 3. ¿Llegan en orden? Para cada producto, miramos si changed_at va siempre hacia delante
by_sku = defaultdict(list)
for e in events:
    by_sku[e["sku"]].append(e)

out_of_order = 0
for sku, evs in by_sku.items():
    dates = [e["changed_at"] for e in evs]           # en el orden en que llegaron
    if dates != sorted(dates):
        out_of_order += 1
print("\n3) Productos distintos:", len(by_sku))
print("   Productos cuyos cambios llegan DESORDENADOS:", out_of_order)

# 4. ¿Qué campos cambian en las actualizaciones (U)?
changed_fields = Counter()
examples = {}
for sku, evs in by_sku.items():
    evs_sorted = sorted(evs, key=lambda e: e["changed_at"])
    previous = None
    for e in evs_sorted:
        if e["op"] == "U" and previous and e["after"]:
            for field, value in e["after"].items():
                if previous.get(field) != value:
                    changed_fields[field] += 1
                    examples.setdefault(field, (sku, e["changed_at"][:10], previous.get(field), value))
        if e["after"]:
            previous = e["after"]

print("\n4) Campos que cambian en las actualizaciones:")
for field, n in changed_fields.most_common():
    sku, day, old, new = examples[field]
    print(f"   {field:<16} {n:>6} veces   ej: {sku} el {day}: {old!r} -> {new!r}")

# 5. ¿Cuándo ocurren los cambios? (cambios por día)
per_day = Counter(e["changed_at"][:10] for e in events if e["op"] != "I")
print("\n5) Días con más cambios (U y D):", per_day.most_common(5))