"""Comandos del pipeline. Uso: python -m retail.pipeline deploy"""
import argparse
from pathlib import Path

from retail.snowflake_db import connect
from datetime import date, timedelta

from retail.bronze import already_loaded, log_load, save_http_response
from retail.source_api import NotPublished, SourceClient

DEPLOY_DIR = Path(__file__).resolve().parent.parent / "sql" / "deploy"

FX_LOOKBACK_DAYS = 10   # margen para tener el tipo vigente del primer día (fines de semana, festivos)



def deploy():
    """Ejecuta, en orden, todos los ficheros .sql de sql/deploy."""
    conn = connect()
    try:
        for sql_file in sorted(DEPLOY_DIR.glob("*.sql")):
            print(f"Ejecutando {sql_file.name}...")
            conn.execute_string(sql_file.read_text())
        print("Deploy completado.")
    finally:
        conn.close()

def days_between(start, end):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def load_store_snapshots(conn, source, start, end):
    for day in days_between(start, end):
        item = f"stores/snapshot/{day.isoformat()}"
        if already_loaded(conn, "stores", item):
            print(f"  {item}: ya cargado, se salta")
            continue
        try:
            payload = source.store_snapshot(day)
        except NotPublished:
            print(f"  {item}: aún no publicado")
            continue
        save_http_response(conn, "stores/snapshot", day, payload)
        log_load(conn, "stores", item, day, len(payload["stores"]))
        print(f"  {item}: {len(payload['stores'])} tiendas")


def load_control_totals(conn, source, start, end):
    for day in days_between(start, end):
        item = f"control-totals/{day.isoformat()}"
        if already_loaded(conn, "control", item):
            print(f"  {item}: ya cargado, se salta")
            continue
        try:
            payload = source.control_totals(day)
        except NotPublished:
            print(f"  {item}: aún no publicado")
            continue
        save_http_response(conn, "control-totals", day, payload)
        log_load(conn, "control", item, day, len(payload["stores"]))
        print(f"  {item}: {len(payload['stores'])} tiendas con totales")


def backfill(start, end):
    conn = connect()
    source = SourceClient()
    try:
        print(f"Backfill {start} -> {end}")
        load_store_snapshots(conn, source, start, end)
        load_control_totals(conn, source, start, end)
        load_fx_rates(conn, source, start, end)
    finally:
        conn.close()


def load_fx_rates(conn, source, start, end):
    fx_from = start - timedelta(days=FX_LOOKBACK_DAYS)
    rates = source.fx_rates(fx_from, end)
    if not rates:
        print(f"  fx-rates {fx_from} -> {end}: sin tipos publicados")
        return
    save_http_response(conn, "fx-rates", end, rates)
    print(f"  fx-rates {fx_from} -> {end}: {len(rates)} días con tipo")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["deploy", "backfill"])
    parser.add_argument("--from", dest="date_from", type=date.fromisoformat)
    parser.add_argument("--to", dest="date_to", type=date.fromisoformat)
    args = parser.parse_args()
    if args.command == "deploy":
        deploy()
    elif args.command == "backfill":
        backfill(args.date_from, args.date_to)


if __name__ == "__main__":
    main()