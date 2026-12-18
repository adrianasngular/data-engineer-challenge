"""Mide la latencia de la API: lanza muchas peticiones variadas y calcula p50, p95 y máximo.

Uso (con la API arrancada con make api):
    .venv/bin/python tools/perf_api.py
"""
import math
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import requests

BASE = "http://localhost:5000"
N_REQUESTS = 500       # cuántas peticiones en total
CONCURRENCY = 8        # cuántas a la vez (simula varios usuarios)
FIRST_DAY = date(2026, 10, 1)
LAST_DAY = date(2026, 11, 11)

_local = threading.local()


def session():
    """Una sesión HTTP por hilo (reutiliza la conexión y es más realista)."""
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
    return _local.s


def random_range():
    """Un rango de fechas al azar dentro del periodo con datos."""
    total_days = (LAST_DAY - FIRST_DAY).days
    start = FIRST_DAY + timedelta(days=random.randint(0, total_days))
    end = min(LAST_DAY, start + timedelta(days=random.randint(0, 41)))
    return start.isoformat(), end.isoformat()


def build_requests(store_codes, countries):
    """Prepara una lista de peticiones variadas a los distintos endpoints."""
    reqs = []
    for _ in range(N_REQUESTS):
        start, end = random_range()
        kind = random.choice(["daily", "store", "top", "freshness"])
        if kind == "daily":
            reqs.append(("daily", "/v1/kpis/daily",
                         {"country": random.choice(countries), "from": start, "to": end}))
        elif kind == "store":
            reqs.append(("store", f"/v1/stores/{random.choice(store_codes)}/kpis",
                         {"from": start, "to": end}))
        elif kind == "top":
            reqs.append(("top", "/v1/products/top",
                         {"country": random.choice(countries), "from": start, "to": end,
                          "limit": random.randint(1, 50)}))
        else:
            reqs.append(("freshness", "/v1/meta/freshness", {}))
    return reqs


def timed_call(req):
    """Lanza una petición y devuelve (tipo, milisegundos, código HTTP)."""
    kind, path, params = req
    t0 = time.perf_counter()
    r = session().get(BASE + path, params=params, timeout=10)
    ms = (time.perf_counter() - t0) * 1000
    return kind, ms, r.status_code


def percentile(values, p):
    """Ordena y coge el valor que deja por debajo el p % de los datos."""
    ordered = sorted(values)
    index = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return ordered[index]


def summary(label, values):
    print(f"{label:<10} n={len(values):>4}  "
          f"p50={percentile(values, 50):6.1f} ms  "
          f"p95={percentile(values, 95):6.1f} ms  "
          f"max={max(values):6.1f} ms")


def main():
    # Sacamos las tiendas reales de la propia API, y los países de su código (ES-BCN-001 -> ES)
    data = requests.get(BASE + "/v1/stores", timeout=10).json()
    stores = data["stores"] if isinstance(data, dict) else data
    store_codes = [s["store_code"] for s in stores]
    countries = sorted({code[:2] for code in store_codes})
    print(f"{len(store_codes)} tiendas, países: {', '.join(countries)}")

    reqs = build_requests(store_codes, countries)

    # Calentamiento: unas pocas peticiones que no contamos
    for req in reqs[:10]:
        timed_call(req)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        results = list(pool.map(timed_call, reqs))
    elapsed = time.perf_counter() - t0

    errors = [r for r in results if r[2] != 200]
    print(f"{len(results)} peticiones en {elapsed:.1f} s "
          f"({len(results) / elapsed:.0f} por segundo), {CONCURRENCY} a la vez, "
          f"{len(errors)} con código distinto de 200\n")

    for kind in ["daily", "store", "top", "freshness"]:
        summary(kind, [ms for k, ms, _ in results if k == kind])
    print("-" * 70)
    all_ms = [ms for _, ms, _ in results]
    summary("TOTAL", all_ms)

    p95 = percentile(all_ms, 95)
    print(f"\n{'OK' if p95 < 300 else 'FALLO'}: p95 = {p95:.1f} ms (objetivo < 300 ms)")


if __name__ == "__main__":
    main()