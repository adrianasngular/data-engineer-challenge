"""API de KPIs (contrato: contracts/serving-api.yaml).  Arranque: uvicorn retail.api:app --port 5000"""
import re
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Optional

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from retail.api_data import DataHolder

COUNTRIES = {"ES", "FR", "MX", "PT", "GB"}
MAX_DAYS = 92
holder = DataHolder(refresh_seconds=30)


# ------------------------------------------------------------------ errores (Problem Details)
class ApiError(Exception):
    def __init__(self, status, title, detail):
        self.status, self.title, self.detail = status, title, detail


def bad_request(detail):
    return ApiError(400, "Bad Request", detail)


# ------------------------------------------------------------------ validación de parámetros
def parse_date(name, value):
    if not value:
        raise bad_request(f"Falta el parámetro obligatorio '{name}' (YYYY-MM-DD)")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise bad_request(f"'{name}' debe tener el formato YYYY-MM-DD: '{value}'")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise bad_request(f"'{name}' no es una fecha válida: '{value}'") from None


def parse_range(date_from, date_to):
    start, end = parse_date("from", date_from), parse_date("to", date_to)
    if start > end:
        raise bad_request(f"'from' ({start}) es posterior a 'to' ({end})")
    if (end - start).days + 1 > MAX_DAYS:
        raise bad_request(f"El rango no puede superar {MAX_DAYS} días")
    return start, end


def parse_country(country):
    if not country:
        raise bad_request("Falta el parámetro obligatorio 'country'")
    if country not in COUNTRIES:
        raise bad_request(f"País desconocido: '{country}'. Valores válidos: {', '.join(sorted(COUNTRIES))}")
    return country


def days_in(start, end):
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def euros(amount_cents):
    return round(amount_cents / 100, 2)


# ------------------------------------------------------------------ la aplicación
@asynccontextmanager
async def lifespan(app):
    holder.start()          # al arrancar: carga los datos y lanza el refresco periódico
    yield


app = FastAPI(title="Retail KPIs API", version="1.0.0", lifespan=lifespan)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    body = {"type": "about:blank", "title": exc.title, "status": exc.status, "detail": exc.detail}
    return JSONResponse(body, status_code=exc.status, media_type="application/problem+json")


@app.get("/v1/meta/freshness")
def freshness():
    data = holder.data
    if data.last_business_date is None:
        raise ApiError(503, "Service Unavailable", "Todavía no hay datos cargados")
    return {"last_business_date": data.last_business_date.isoformat(),
            "loaded_at": data.loaded_at.isoformat() + "Z"}


@app.get("/v1/kpis/daily")
def daily_kpis(country: Optional[str] = None,
               date_from: Optional[str] = Query(None, alias="from"),
               date_to: Optional[str] = Query(None, alias="to")):
    code = parse_country(country)
    start, end = parse_range(date_from, date_to)
    data = holder.data

    days = []
    totals = {"tickets": 0, "sales_units": 0, "sales_net_eur": 0, "returns_net_eur": 0}
    for day in days_in(start, end):
        m = data.country_days.get((code, day))
        if m is None:
            m = {"tickets": 0, "sales_units": 0, "sales_net_eur": 0, "returns_net_eur": 0}
        days.append({
            "date": day.isoformat(),
            "has_data": (code, day) in data.country_days,
            "tickets": m["tickets"],
            "sales_units": m["sales_units"],
            "sales_net_eur": euros(m["sales_net_eur"]),
            "returns_net_eur": euros(m["returns_net_eur"]),
        })
        for key in totals:
            totals[key] += m[key]

    return {"country": code, "currency": "EUR", "from": start.isoformat(), "to": end.isoformat(),
            "days": days,
            "totals": {"tickets": totals["tickets"], "sales_units": totals["sales_units"],
                       "sales_net_eur": euros(totals["sales_net_eur"]),
                       "returns_net_eur": euros(totals["returns_net_eur"])}}

@app.get("/v1/stores/{store_code}/kpis")
def store_kpis(store_code: str,
               date_from: Optional[str] = Query(None, alias="from"),
               date_to: Optional[str] = Query(None, alias="to")):
    start, end = parse_range(date_from, date_to)
    data = holder.data
    store = data.stores.get(store_code)
    if store is None:
        raise ApiError(404, "Not Found", f"La tienda '{store_code}' no existe")

    empty = {"tickets": 0, "sales_units": 0, "sales_net_local": 0, "sales_net_eur": 0,
             "returns_units": 0, "returns_net_local": 0, "returns_net_eur": 0}
    days = []
    totals = dict(empty)
    for day in days_in(start, end):
        m = data.store_days.get((store_code, day), empty)
        days.append({
            "date": day.isoformat(),
            "has_data": (store_code, day) in data.store_days,
            "tickets": m["tickets"],
            "sales_units": m["sales_units"],
            "sales_net_local": euros(m["sales_net_local"]),
            "sales_net_eur": euros(m["sales_net_eur"]),
            "returns_units": m["returns_units"],
            "returns_net_local": euros(m["returns_net_local"]),
        })
        for key in totals:
            totals[key] += m[key]

    # Tasa de devolución: unidades devueltas / unidades vendidas, con 4 decimales (null si no hubo ventas)
    returns_rate = round(totals["returns_units"] / totals["sales_units"], 4) if totals["sales_units"] else None

    return {"store_code": store_code, "country_code": store["country_code"], "currency": store["currency"],
            "region": store["region"], "from": start.isoformat(), "to": end.isoformat(),
            "days": days,
            "totals": {"tickets": totals["tickets"], "sales_units": totals["sales_units"],
                       "sales_net_local": euros(totals["sales_net_local"]),
                       "sales_net_eur": euros(totals["sales_net_eur"]),
                       "returns_units": totals["returns_units"],
                       "returns_net_local": euros(totals["returns_net_local"]),
                       "returns_rate": returns_rate}}


@app.get("/v1/products/top")
def top_products(country: Optional[str] = None,
                 date_from: Optional[str] = Query(None, alias="from"),
                 date_to: Optional[str] = Query(None, alias="to"),
                 limit: Optional[str] = None):
    code = parse_country(country)
    start, end = parse_range(date_from, date_to)
    if limit is None or limit == "":
        n = 10
    else:
        try:
            n = int(limit)
        except ValueError:
            raise bad_request(f"'limit' debe ser un número entero entre 1 y 50: '{limit}'") from None
        if not 1 <= n <= 50:
            raise bad_request(f"'limit' debe estar entre 1 y 50: {n}")

    # Sumamos, para cada modelo, sus unidades y ventas de todos los días del rango
    per_model = {}                                     # model_code -> [unidades, céntimos EUR]
    for day in days_in(start, end):
        for model, units, amount in holder.data.model_days.get((code, day), []):
            acc = per_model.setdefault(model, [0, 0])
            acc[0] += units
            acc[1] += amount

    # Orden: ventas en EUR de mayor a menor y, a igualdad, código de modelo ascendente
    ranking = sorted(per_model.items(), key=lambda item: (-item[1][1], item[0]))[:n]

    items = []
    for rank, (model, (units, amount)) in enumerate(ranking, start=1):
        name, family = holder.data.models.get(model, (None, None))
        items.append({"rank": rank, "model_code": model, "model_name": name, "family": family,
                      "units": units, "sales_net_eur": euros(amount)})
    return {"country": code, "from": start.isoformat(), "to": end.isoformat(), "items": items}


@app.get("/v1/stores")
def list_stores(country: Optional[str] = None):
    """Extra (no está en el contrato): la lista de tiendas, para el selector del dashboard."""
    return {"stores": [{"store_code": code, **info} for code, info in sorted(holder.data.stores.items())
                       if country is None or info["country_code"] == country]}