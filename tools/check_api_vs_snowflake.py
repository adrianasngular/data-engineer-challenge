"""Comprueba que la API devuelve lo mismo que Snowflake para TODOS los países, tiendas y tops.

Uso (desde la raíz del proyecto y con la API arrancada con make api):
    .venv/bin/python -m tools.check_api_vs_snowflake
"""
from datetime import timedelta

import requests

from retail.snowflake_db import connect

BASE = "http://localhost:5000"
TOLERANCE = 0.011  # céntimo de margen por redondeos
MAX_DAYS = 92      # máximo de días por petición que admite la API

failures = []


def api(path, params=None):
    r = requests.get(BASE + path, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def check(label, api_value, sql_value, money=False):
    """Compara un valor de la API con el de Snowflake y apunta la diferencia si no coinciden."""
    if money:
        ok = abs(float(api_value) - float(sql_value)) <= TOLERANCE
    else:
        ok = int(api_value) == int(sql_value)
    if not ok:
        failures.append(f"{label}: API={api_value}  Snowflake={sql_value}")
    return ok


def main():
    conn = connect()
    cur = conn.cursor()

    # Periodo a comprobar: todo lo que hay en la vista (como mucho 92 días, el límite de la API)
    cur.execute("SELECT MIN(BUSINESS_DATE), MAX(BUSINESS_DATE) FROM GOLD.V_SALES_LINES")
    first, last = cur.fetchone()
    first = max(first, last - timedelta(days=MAX_DAYS - 1))
    period = {"from": first.isoformat(), "to": last.isoformat()}
    n_days = (last - first).days + 1
    print(f"Periodo comprobado: {period['from']} a {period['to']} ({n_days} días)\n")

    # ---------- 1) KPIs por país ----------
    cur.execute("""
        SELECT COUNTRY_CODE,
               COUNT(DISTINCT IFF(LINE_TYPE = 'SALE', STORE_CODE || '|' || BUSINESS_DATE || '|' || TICKET_ID, NULL)),
               SUM(IFF(LINE_TYPE = 'SALE', QUANTITY, 0)),
               SUM(IFF(LINE_TYPE = 'SALE', NET_AMOUNT_EUR, 0)),
               SUM(IFF(LINE_TYPE = 'RETURN', NET_AMOUNT_EUR, 0))
        FROM GOLD.V_SALES_LINES
        WHERE BUSINESS_DATE BETWEEN %s AND %s
        GROUP BY 1 ORDER BY 1
    """, (first, last))
    countries = []
    for country, tickets, units, sales, returns in cur.fetchall():
        countries.append(country)
        body = api("/v1/kpis/daily", {"country": country, **period})
        t = body["totals"]
        ok = all([
            check(f"{country} tickets", t["tickets"], tickets),
            check(f"{country} unidades", t["sales_units"], units),
            check(f"{country} ventas EUR", t["sales_net_eur"], sales, money=True),
            check(f"{country} devoluciones EUR", t["returns_net_eur"], returns, money=True),
            check(f"{country} nº de días", len(body["days"]), n_days),
        ])
        print(f"{'OK   ' if ok else 'FALLO'} país {country}")

    # ---------- 2) KPIs por tienda ----------
    cur.execute("""
        SELECT STORE_CODE,
               COUNT(DISTINCT IFF(LINE_TYPE = 'SALE', BUSINESS_DATE || '|' || TICKET_ID, NULL)),
               SUM(IFF(LINE_TYPE = 'SALE', QUANTITY, 0)),
               SUM(IFF(LINE_TYPE = 'SALE', NET_AMOUNT_LOCAL, 0)),
               SUM(IFF(LINE_TYPE = 'SALE', NET_AMOUNT_EUR, 0)),
               SUM(IFF(LINE_TYPE = 'RETURN', QUANTITY, 0)),
               SUM(IFF(LINE_TYPE = 'RETURN', NET_AMOUNT_LOCAL, 0))
        FROM GOLD.V_SALES_LINES
        WHERE BUSINESS_DATE BETWEEN %s AND %s
        GROUP BY 1 ORDER BY 1
    """, (first, last))
    store_rows = cur.fetchall()
    stores_ok = 0
    for store, tickets, units, sales_local, sales_eur, ret_units, ret_local in store_rows:
        t = api(f"/v1/stores/{store}/kpis", period)["totals"]
        ok = all([
            check(f"{store} tickets", t["tickets"], tickets),
            check(f"{store} unidades", t["sales_units"], units),
            check(f"{store} ventas local", t["sales_net_local"], sales_local, money=True),
            check(f"{store} ventas EUR", t["sales_net_eur"], sales_eur, money=True),
            check(f"{store} uds devueltas", t["returns_units"], ret_units),
            check(f"{store} devoluciones local", t["returns_net_local"], ret_local, money=True),
        ])
        stores_ok += ok
    print(f"{'OK   ' if stores_ok == len(store_rows) else 'FALLO'} tiendas: {stores_ok}/{len(store_rows)} coinciden")

    # La lista de tiendas de la API (la que usa el dashboard) contiene todas las que venden
    data = api("/v1/stores")
    api_stores = {s["store_code"] for s in (data if isinstance(data, list) else data["stores"])}
    missing = {row[0] for row in store_rows} - api_stores
    if missing:
        failures.append(f"Tiendas con ventas que no salen en /v1/stores: {sorted(missing)}")
    print(f"{'OK   ' if not missing else 'FALLO'} /v1/stores incluye todas las tiendas con ventas")

    # ---------- 3) Top 10 de modelos por país ----------
    cur.execute("""
        SELECT COUNTRY_CODE, MODEL_CODE, SUM(QUANTITY), SUM(NET_AMOUNT_EUR)
        FROM GOLD.V_SALES_LINES
        WHERE BUSINESS_DATE BETWEEN %s AND %s AND LINE_TYPE = 'SALE'
        GROUP BY 1, 2
        QUALIFY ROW_NUMBER() OVER (PARTITION BY COUNTRY_CODE ORDER BY SUM(NET_AMOUNT_EUR) DESC, MODEL_CODE) <= 10
        ORDER BY 1, SUM(NET_AMOUNT_EUR) DESC, MODEL_CODE
    """, (first, last))
    expected = {}
    for country, model, units, sales in cur.fetchall():
        expected.setdefault(country, []).append((model, units, sales))
    for country in countries:
        items = api("/v1/products/top", {"country": country, "limit": 10, **period})["items"]
        ok = len(items) == len(expected[country])
        for item, (model, units, sales) in zip(items, expected[country]):
            ok &= item["model_code"] == model
            ok &= check(f"top {country} {model} unidades", item["units"], units)
            ok &= check(f"top {country} {model} ventas", item["sales_net_eur"], sales, money=True)
        if not ok:
            failures.append(f"top {country}: el orden o los valores no coinciden")
        print(f"{'OK   ' if ok else 'FALLO'} top 10 {country}")

    conn.close()

    print()
    if failures:
        print(f"{len(failures)} diferencias:")
        for f in failures[:30]:
            print("  -", f)
    else:
        print("TODO CUADRA: la API coincide con Snowflake en países, tiendas y tops.")


if __name__ == "__main__":
    main()