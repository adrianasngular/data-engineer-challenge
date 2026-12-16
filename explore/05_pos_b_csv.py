import csv
import gzip
import io
import time
from collections import Counter

import requests

BASE_URL = "http://localhost:3001"
HEADERS = {"X-API-Key": "de-test-2026"}


def get(path, params=None):
    """Petición con reintentos. Devuelve la respuesta entera (nos sirve para JSON y para ficheros)."""
    for attempt in range(5):
        resp = requests.get(f"{BASE_URL}{path}", headers=HEADERS, params=params)
        if resp.status_code == 200:
            return resp
        print(f"  {path} -> {resp.status_code}, reintento {attempt + 1}")
        time.sleep(1)
    raise RuntimeError(f"Falló {path}")


clock = get("/v1/clock").json()
files = get("/v1/exports", {"from": clock["period_start"], "to": clock["period_end"]}).json()["files"]
print("Ficheros disponibles:", len(files))
print("Ejemplo de metadatos:", files[0])

all_rows = []
for meta in files:
    content = get(meta["url"]).content                     # bytes del fichero comprimido
    text = gzip.decompress(content).decode("utf-8")        # descomprimir y pasar a texto
    rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
    for row in rows:
        row["_export_date"] = meta["export_date"]          # apuntamos de qué fichero viene cada fila
    all_rows.extend(rows)

    # Mostramos las 2 primeras filas de algunos ficheros para comparar
    if meta["export_date"] in ("2026-10-01", "2026-10-11", "2026-10-12"):
        print(f"\n--- {meta['file']} ---")
        print("Cabecera:", list(rows[0].keys())[:-1])
        for row in rows[:2]:
            print("  ", {k: v for k, v in row.items() if k != "_export_date"})

print("\nFilas totales:", len(all_rows))

# 1. ¿Hay filas repetidas (mismo ticket y línea en varios ficheros)?
keys = Counter((r["ticket_id"], r["line_no"]) for r in all_rows)
print("Líneas que aparecen más de una vez:", sum(1 for n in keys.values() if n > 1))

# 2. ¿La fecha de la venta coincide con la del fichero en que llega?
lag = Counter(r["local_datetime"][:10] == r["_export_date"] for r in all_rows)
print("¿Venta del mismo día que el fichero? ->", dict(lag))

# 3. ¿Cómo vienen los decimales en cada país?
decimals = Counter((r["store_code"][:2], "coma" if "," in r["net_amount"] else "punto") for r in all_rows)
print("Separador decimal por país:", dict(decimals))

# 4. ¿Es el neto menor que el bruto, como debería?
def to_number(text):
    return float(text.replace(",", "."))

check = Counter()
for r in all_rows:
    ok = abs(to_number(r["net_amount"])) <= abs(to_number(r["gross_amount"]))
    check[(r["_export_date"] >= "2026-10-12", "neto <= bruto" if ok else "NETO > BRUTO")] += 1
print("Neto frente a bruto (¿fichero del 12-oct o posterior?, resultado):", dict(check))