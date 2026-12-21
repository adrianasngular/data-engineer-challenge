"""Prueba el servidor MCP como lo haría un asistente: lista las herramientas y llama a cada una.

Uso (con make api y make mcp arrancados):
    .venv/bin/python -m tools.try_mcp
"""
import asyncio
import json

from mcp import ClientSession
try:                                    # el nombre cambia según la versión de la librería
    from mcp.client.streamable_http import streamable_http_client
except ImportError:
    from mcp.client.streamable_http import streamablehttp_client as streamable_http_client

URL = "http://localhost:7000/mcp"

CALLS = [
    ("get_freshness", {}),
    ("get_daily_kpis", {"country": "ES", "date_from": "2026-10-05", "date_to": "2026-10-11"}),
    ("get_store_kpis", {"store_code": "ES-BCN-001", "date_from": "2026-10-15", "date_to": "2026-10-25"}),
    ("get_top_products", {"country": "ES", "date_from": "2026-10-01", "date_to": "2026-10-31", "limit": 3}),
    ("get_daily_kpis", {"country": "XX", "date_from": "2026-10-05", "date_to": "2026-10-11"}),   # error a propósito
]

async def main():
    async with streamable_http_client(URL) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("Herramientas:", ", ".join(t.name for t in tools.tools))

            for name, args in CALLS:
                result = await session.call_tool(name, args)
                text = result.content[0].text if result.content else ""
                status = "ERROR" if result.isError else "OK   "
                try:
                    preview = json.dumps(json.loads(text), ensure_ascii=False)[:160]
                except ValueError:
                    preview = text[:160]
                print(f"\n{status} {name}({args})\n      {preview}")


if __name__ == "__main__":
    asyncio.run(main())