"""Los datos que sirve la API: los agregados de gold, cargados en memoria y refrescados solos.

Los importes se guardan en CÉNTIMOS (números enteros) para sumarlos sin errores de redondeo.
"""
import threading
import time
from decimal import Decimal

from retail.snowflake_db import connect

METRICS = ["tickets", "sales_units", "sales_net_local", "sales_net_eur",
           "returns_units", "returns_net_local", "returns_net_eur"]


def cents(value):
    """Importe en euros (o moneda local) -> céntimos enteros. 12.34 -> 1234"""
    return int((Decimal(str(value or 0)) * 100).to_integral_value())


def query(conn, sql):
    """Ejecuta una consulta y devuelve una lista de diccionarios {columna: valor}."""
    cur = conn.cursor()
    cur.execute(sql)
    columns = [c[0] for c in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


class Data:
    """Una "foto" de los datos. Se sustituye entera cuando hay datos nuevos."""

    def __init__(self):
        self.last_business_date = None
        self.loaded_at = None
        self.stores = {}         # store_code -> {"country_code", "currency", "region"}
        self.store_days = {}     # (store_code, fecha) -> métricas
        self.country_days = {}   # (país, fecha) -> métricas sumadas de sus tiendas
        self.model_days = {}     # (país, fecha) -> lista de (model_code, unidades, céntimos EUR)
        self.models = {}         # model_code -> (nombre, familia actual)


def read_watermark(conn):
    rows = query(conn, "SELECT VALUE_DATE, UPDATED_AT FROM OPS.WATERMARKS WHERE NAME = 'LAST_BUSINESS_DATE'")
    return (rows[0]["VALUE_DATE"], rows[0]["UPDATED_AT"]) if rows else (None, None)


def load_data():
    """Lee de Snowflake los agregados de gold y construye una foto nueva."""
    conn = connect()
    try:
        data = Data()
        data.last_business_date, data.loaded_at = read_watermark(conn)

        for s in query(conn, "SELECT STORE_CODE, COUNTRY_CODE, CURRENCY, REGION FROM GOLD.DIM_STORE WHERE IS_CURRENT"):
            data.stores[s["STORE_CODE"]] = {"country_code": s["COUNTRY_CODE"], "currency": s["CURRENCY"],
                                            "region": s["REGION"]}

        for r in query(conn, "SELECT * FROM GOLD.AGG_STORE_DAILY"):
            metrics = {
                "tickets": int(r["TICKETS"]),
                "sales_units": int(r["SALES_UNITS"]),
                "sales_net_local": cents(r["SALES_NET_LOCAL"]),
                "sales_net_eur": cents(r["SALES_NET_EUR"]),
                "returns_units": int(r["RETURNS_UNITS"]),
                "returns_net_local": cents(r["RETURNS_NET_LOCAL"]),
                "returns_net_eur": cents(r["RETURNS_NET_EUR"]),
            }
            data.store_days[(r["STORE_CODE"], r["BUSINESS_DATE"])] = metrics
            # El país de un día es la suma de sus tiendas
            country = data.country_days.setdefault((r["COUNTRY_CODE"], r["BUSINESS_DATE"]),
                                                   {m: 0 for m in METRICS})
            for m in METRICS:
                country[m] += metrics[m]

        for r in query(conn, "SELECT * FROM GOLD.AGG_MODEL_COUNTRY_DAILY"):
            data.model_days.setdefault((r["COUNTRY_CODE"], r["BUSINESS_DATE"]), []).append(
                (r["MODEL_CODE"], int(r["SALES_UNITS"]), cents(r["SALES_NET_EUR"])))

        for r in query(conn, "SELECT * FROM GOLD.DIM_MODEL"):
            data.models[r["MODEL_CODE"]] = (r["MODEL_NAME"], r["CURRENT_FAMILY"])

        print(f"Datos cargados: {len(data.store_days)} tienda-días, hasta {data.last_business_date}")
        return data
    finally:
        conn.close()


class DataHolder:
    """Guarda la foto vigente y, cada N segundos, la recarga si la marca de agua ha cambiado."""

    def __init__(self, refresh_seconds=30):
        self.refresh_seconds = refresh_seconds
        self.data = Data()
        self.marker = None

    def refresh(self):
        try:
            conn = connect()
            try:
                marker = read_watermark(conn)
            finally:
                conn.close()
            if marker != self.marker or self.data.loaded_at is None:
                self.data = load_data()       # la foto nueva sustituye a la vieja de golpe
                self.marker = marker
        except Exception as e:                # si Snowflake falla, seguimos sirviendo la foto anterior
            print(f"No se pudo refrescar: {e}")

    def start(self):
        self.refresh()

        def loop():
            while True:
                time.sleep(self.refresh_seconds)
                self.refresh()

        threading.Thread(target=loop, daemon=True).start()