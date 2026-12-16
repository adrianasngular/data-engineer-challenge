import time
from datetime import date, timedelta

import requests

BASE_URL = "http://localhost:3001"
HEADERS = {"X-API-Key": "de-test-2026"}


def get(path, params=None):
    for attempt in range(5):
        resp = requests.get(f"{BASE_URL}{path}", headers=HEADERS, params=params)
        if resp.status_code == 200:
            return resp.json()
        print(f"  {path} {params} -> {resp.status_code}, reintento {attempt + 1}")
        time.sleep(1)
    raise RuntimeError(f"Falló {path}")


clock = get("/v1/clock")
start = date.fromisoformat(clock["period_start"])
end = date.fromisoformat(clock["period_end"])

# ------------------------------------------------------------------ TIPOS DE CAMBIO
rates = get("/v1/fx-rates", {"from": start.isoformat(), "to": end.isoformat()})
print("TIPOS DE CAMBIO")
print("  Ejemplo:", rates[0])
print("  Días con tipo publicado:", len(rates))

published = {r["date"] for r in rates}
missing = []
day = start
while day <= end:
    if day.isoformat() not in published:
        missing.append(f"{day.isoformat()} ({day.strftime('%A')})")   # %A = nombre del día de la semana
    day += timedelta(days=1)
print("  Días SIN tipo publicado:", missing)

# ------------------------------------------------------------------ TOTALES DE CONTROL
control = get("/v1/control-totals", {"date": "2026-10-05"})
print("\nTOTALES DE CONTROL del 2026-10-05")
print("  Claves de la respuesta:", list(control.keys()))
print("  Tiendas con totales:", len(control["stores"]))
for row in control["stores"][:3]:
    print("  ", row)