"""Servidor MCP (streamable HTTP en :7000/mcp) que expone los KPIs a asistentes de IA.

Cada herramienta llama al endpoint equivalente de la API y devuelve exactamente su JSON. Así hay una sola
implementación de las reglas (la API, ya probada) y ninguna lógica duplicada aquí.

Uso:  python -m retail.mcp_server   (o make mcp, en segundo plano)
"""
import os

import requests
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

API = os.environ.get("API_BASE_URL", "http://localhost:5000").rstrip("/")

mcp = FastMCP(
    "retail-kpis",
    instructions=("KPIs de ventas de una cadena de moda con tiendas en ES, FR, PT, GB y MX. Importes netos "
                  "sin impuestos; los de país, en EUR. Fechas YYYY-MM-DD, rangos inclusivos de hasta 92 días. "
                  "Usa get_freshness para saber hasta qué día hay datos."),
    host="0.0.0.0",
    port=int(os.environ.get("MCP_PORT", "7000")),
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    # Se accede como localhost o como host.docker.internal; la protección DNS-rebinding rechazaría el segundo
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def call_api(path, params=None):
    """Llama a la API y devuelve su JSON. Si la API responde con error, lo devuelve como error de la herramienta."""
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    try:
        response = requests.get(f"{API}{path}", params=clean, timeout=30)
    except requests.RequestException as e:
        raise ToolError(f"La API no responde en {API}: {e}") from None
    if response.status_code != 200:
        raise ToolError(response.text)        # el Problem Details de la API, tal cual
    return response.json()


@mcp.tool()
def get_daily_kpis(country: str, date_from: str, date_to: str) -> dict:
    """KPIs diarios de un país en EUR: tickets, unidades, ventas y devoluciones netas. Igual que GET /v1/kpis/daily.

    Args:
        country: ES, FR, MX, PT o GB.
        date_from: primer día (YYYY-MM-DD), incluido.
        date_to: último día (YYYY-MM-DD), incluido.
    """
    return call_api("/v1/kpis/daily", {"country": country, "from": date_from, "to": date_to})


@mcp.tool()
def get_store_kpis(store_code: str, date_from: str, date_to: str) -> dict:
    """KPIs diarios de una tienda en moneda local y en EUR, con su región y su tasa de devolución.
    Igual que GET /v1/stores/{store_code}/kpis.

    Args:
        store_code: código de tienda, por ejemplo ES-MAD-001.
        date_from: primer día (YYYY-MM-DD), incluido.
        date_to: último día (YYYY-MM-DD), incluido.
    """
    return call_api(f"/v1/stores/{store_code}/kpis", {"from": date_from, "to": date_to})


@mcp.tool()
def get_top_products(country: str, date_from: str, date_to: str, limit: int = 10) -> dict:
    """Modelos más vendidos de un país por ventas netas en EUR, con su familia actual.
    Igual que GET /v1/products/top.

    Args:
        country: ES, FR, MX, PT o GB.
        date_from: primer día (YYYY-MM-DD), incluido.
        date_to: último día (YYYY-MM-DD), incluido.
        limit: número de modelos, de 1 a 50.
    """
    return call_api("/v1/products/top", {"country": country, "from": date_from, "to": date_to, "limit": limit})


@mcp.tool()
def get_freshness() -> dict:
    """Último día de negocio con datos y momento de la última carga. Igual que GET /v1/meta/freshness."""
    return call_api("/v1/meta/freshness")


@mcp.tool()
def list_stores(country: str | None = None) -> dict:
    """Extra: tiendas con su país, moneda y región actual, opcionalmente filtradas por país. Útil para saber
    qué store_code pasar a get_store_kpis."""
    return call_api("/v1/stores", {"country": country})


if __name__ == "__main__":
    mcp.run(transport="streamable-http")