import time
from datetime import date, timedelta

import requests

BASE_URL = "http://localhost:3001"
HEADERS = {"X-API-Key": "de-test-2026"}


def get(path, params=None):
    """Hace una petición y la reintenta si el origen falla (429 o 5xx)."""
    for attempt in range(5):
        resp = requests.get(f"{BASE_URL}{path}", headers=HEADERS, params=params)
        if resp.status_code == 200:
            return resp.json()
        print(f"  {path} {params} -> {resp.status_code}, reintento {attempt + 1}")
        time.sleep(1)
    raise RuntimeError(f"Falló {path} {params}")


clock = get("/v1/clock")
start = date.fromisoformat(clock["period_start"])
end = date.fromisoformat(clock["as_of"]) - timedelta(days=1)   # último día publicado

previous = None
day = start
while day <= end:
    stores = get("/v1/stores/snapshot", {"date": day.isoformat()})["stores"]
    current = {s["store_code"]: s for s in stores}   # diccionario: código de tienda -> datos

    if previous is None:
        print(day, "->", len(current), "tiendas (primer día)")
    else:
        for code, store in current.items():
            if code not in previous:
                print(day, "TIENDA NUEVA:", code, store["region"])
            elif store != previous[code]:
                for field in store:
                    if store[field] != previous[code][field]:
                        print(day, "CAMBIO:", code, field, previous[code][field], "->", store[field])
        for code in previous:
            if code not in current:
                print(day, "TIENDA DESAPARECIDA:", code)

    previous = current
    day += timedelta(days=1)