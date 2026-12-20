"""Tests de la API contra el contrato (contracts/serving-api.yaml), con datos inventados y sin Snowflake."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from retail import api
from retail.api_data import Data

D1, D2, D3 = date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7)


def metrics(tickets, units, net_local, net_eur, ret_units, ret_local, ret_eur):
    """Métricas de un día, con los importes en céntimos (como los guarda Data)."""
    return {"tickets": tickets, "sales_units": units, "sales_net_local": net_local, "sales_net_eur": net_eur,
            "returns_units": ret_units, "returns_net_local": ret_local, "returns_net_eur": ret_eur}


def fake_data():
    data = Data()
    data.last_business_date = D3
    data.loaded_at = datetime(2026, 10, 8, 6, 0, 0)
    data.stores = {
        "ES-MAD-001": {"country_code": "ES", "currency": "EUR", "region": "IBERIA-CENTRO"},
        "ES-NEW-001": {"country_code": "ES", "currency": "EUR", "region": "IBERIA-SUR"},   # sin ventas
        "MX-MEX-001": {"country_code": "MX", "currency": "MXN", "region": "LATAM-MX"},
    }
    data.store_days = {
        ("ES-MAD-001", D1): metrics(10, 20, 100000, 100000, 2, 5000, 5000),
        ("ES-MAD-001", D3): metrics(5, 10, 50050, 50050, 0, 0, 0),        # el 6 (D2) no hay actividad
        ("MX-MEX-001", D1): metrics(3, 4, 195391, 10000, 1, 19539, 1000),
    }
    data.country_days = {
        ("ES", D1): metrics(10, 20, 100000, 100000, 2, 5000, 5000),
        ("ES", D3): metrics(5, 10, 50050, 50050, 0, 0, 0),
        ("MX", D1): metrics(3, 4, 195391, 10000, 1, 19539, 1000),
    }
    data.model_days = {
        ("ES", D1): [("M2", 5, 30000), ("M1", 3, 30000), ("M3", 1, 5000)],   # M1 y M2 empatan a 300 €
        ("ES", D3): [("M3", 2, 40000)],                                     # M3 suma 450 € en total
    }
    data.models = {"M1": ("Modelo uno", "CHAQUETAS"), "M2": ("Modelo dos", "VESTIDOS"),
                   "M3": ("Modelo tres", "ABRIGOS")}
    return data


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api.holder, "data", fake_data())
    monkeypatch.setattr(api.holder, "start", lambda: None)   # nunca conectar con Snowflake
    with TestClient(api.app) as c:
        yield c


def assert_problem(response, status):
    """Error en formato Problem Details (RFC 7807)."""
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == status
    assert body["title"]


# ---------------------------------------------------------------- freshness
def test_freshness(client):
    body = client.get("/v1/meta/freshness").json()
    assert body["last_business_date"] == "2026-10-07"
    assert body["loaded_at"].endswith("Z")


def test_freshness_sin_datos_devuelve_503(monkeypatch):
    monkeypatch.setattr(api.holder, "data", Data())
    monkeypatch.setattr(api.holder, "start", lambda: None)
    with TestClient(api.app) as c:
        assert_problem(c.get("/v1/meta/freshness"), 503)


# ---------------------------------------------------------------- KPIs diarios de país
def test_daily_incluye_todos_los_dias_y_los_vacios_a_cero(client):
    body = client.get("/v1/kpis/daily", params={"country": "ES", "from": "2026-10-05", "to": "2026-10-07"}).json()
    assert [d["date"] for d in body["days"]] == ["2026-10-05", "2026-10-06", "2026-10-07"]
    empty_day = body["days"][1]
    assert empty_day["has_data"] is False
    assert (empty_day["tickets"], empty_day["sales_net_eur"]) == (0, 0)
    assert body["currency"] == "EUR"
    assert body["totals"] == {"tickets": 15, "sales_units": 30, "sales_net_eur": 1500.5, "returns_net_eur": 50.0}


def test_rango_de_92_dias_es_valido(client):
    r = client.get("/v1/kpis/daily", params={"country": "ES", "from": "2026-01-01", "to": "2026-04-02"})
    assert r.status_code == 200
    assert len(r.json()["days"]) == 92


@pytest.mark.parametrize("path, params", [
    ("/v1/kpis/daily", {"from": "2026-10-05", "to": "2026-10-07"}),                         # falta country
    ("/v1/kpis/daily", {"country": "XX", "from": "2026-10-05", "to": "2026-10-07"}),        # país desconocido
    ("/v1/kpis/daily", {"country": "ES", "from": "05/10/2026", "to": "2026-10-07"}),        # formato
    ("/v1/kpis/daily", {"country": "ES", "from": "2026-02-30", "to": "2026-03-01"}),        # fecha imposible
    ("/v1/kpis/daily", {"country": "ES", "from": "2026-10-07", "to": "2026-10-05"}),        # from > to
    ("/v1/kpis/daily", {"country": "ES", "from": "2026-01-01", "to": "2026-04-03"}),        # 93 días
    ("/v1/products/top", {"country": "ES", "from": "2026-10-05", "to": "2026-10-07", "limit": "0"}),
    ("/v1/products/top", {"country": "ES", "from": "2026-10-05", "to": "2026-10-07", "limit": "51"}),
    ("/v1/products/top", {"country": "ES", "from": "2026-10-05", "to": "2026-10-07", "limit": "abc"}),
    ("/v1/stores/ES-MAD-001/kpis", {"from": "2026-10-05"}),                                 # falta to
])
def test_parametros_invalidos_devuelven_400_problem_details(client, path, params):
    assert_problem(client.get(path, params=params), 400)


# ---------------------------------------------------------------- KPIs de tienda
def test_tienda_inexistente_devuelve_404(client):
    assert_problem(client.get("/v1/stores/ZZ-NOPE-999/kpis", params={"from": "2026-10-05", "to": "2026-10-07"}), 404)


def test_tienda_en_moneda_local_y_euros_con_tasa_de_devolucion(client):
    body = client.get("/v1/stores/MX-MEX-001/kpis", params={"from": "2026-10-05", "to": "2026-10-07"}).json()
    assert (body["currency"], body["region"], body["country_code"]) == ("MXN", "LATAM-MX", "MX")
    totals = body["totals"]
    assert totals["sales_net_local"] == 1953.91
    assert totals["sales_net_eur"] == 100.0
    assert totals["returns_rate"] == 0.25                 # 1 unidad devuelta / 4 vendidas


def test_tienda_sin_ventas_tiene_tasa_de_devolucion_null(client):
    body = client.get("/v1/stores/ES-NEW-001/kpis", params={"from": "2026-10-05", "to": "2026-10-07"}).json()
    assert body["totals"]["returns_rate"] is None
    assert all(d["has_data"] is False for d in body["days"])


# ---------------------------------------------------------------- top de modelos
def test_top_ordena_por_ventas_y_desempata_por_model_code(client):
    items = client.get("/v1/products/top", params={"country": "ES", "from": "2026-10-05", "to": "2026-10-07"}).json()["items"]
    assert [(i["rank"], i["model_code"], i["sales_net_eur"]) for i in items] == [
        (1, "M3", 450.0), (2, "M1", 300.0), (3, "M2", 300.0)]
    assert items[0]["family"] == "ABRIGOS"
    assert items[0]["units"] == 3


def test_top_respeta_el_limit(client):
    items = client.get("/v1/products/top",
                       params={"country": "ES", "from": "2026-10-05", "to": "2026-10-07", "limit": "1"}).json()["items"]
    assert [i["model_code"] for i in items] == ["M3"]


def test_top_sin_ventas_devuelve_lista_vacia(client):
    body = client.get("/v1/products/top", params={"country": "MX", "from": "2026-10-05", "to": "2026-10-07"}).json()
    assert body["items"] == []


# ---------------------------------------------------------------- lista de tiendas (extra)
def test_lista_de_tiendas_filtrada_por_pais(client):
    body = client.get("/v1/stores", params={"country": "MX"}).json()
    assert [s["store_code"] for s in body["stores"]] == ["MX-MEX-001"]