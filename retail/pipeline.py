"""Comandos del pipeline. Uso: python -m retail.pipeline {deploy|backfill|run-day|transform}"""
import argparse
from datetime import date, timedelta
from pathlib import Path

from retail.bronze import already_loaded, load_pos_b_export, log_load, save_http_response
from retail.kafka_ingest import ingest_kafka
from retail.quality import run_checks
from retail.snowflake_db import connect
from retail.source_api import NotPublished, SourceClient

ROOT = Path(__file__).resolve().parent.parent
DEPLOY_DIR = ROOT / "sql" / "deploy"
TRANSFORM_DIR = ROOT / "sql" / "transform"
FX_LOOKBACK_DAYS = 10   # margen para tener el tipo vigente del primer día (fines de semana, festivos)


# ------------------------------------------------------------------ deploy y transformaciones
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


def run_transforms(conn):
    """Recalcula silver y gold desde bronze, ejecutando en orden sql/transform."""
    for sql_file in sorted(TRANSFORM_DIR.glob("*.sql")):
        print(f"  Transformando {sql_file.name}...")
        conn.execute_string(sql_file.read_text())


# ------------------------------------------------------------------ marca de agua
def last_business_date(conn):
    cur = conn.cursor()
    cur.execute("SELECT VALUE_DATE FROM OPS.WATERMARKS WHERE NAME = 'LAST_BUSINESS_DATE'")
    row = cur.fetchone()
    return row[0] if row else None


def save_watermark(conn, day):
    """Guarda el último día de negocio integrado. Nunca retrocede (GREATEST)."""
    conn.cursor().execute("""
        MERGE INTO OPS.WATERMARKS t
        USING (SELECT 'LAST_BUSINESS_DATE' AS NAME, %s::DATE AS VALUE_DATE) s
        ON t.NAME = s.NAME
        WHEN MATCHED THEN UPDATE SET VALUE_DATE = GREATEST(t.VALUE_DATE, s.VALUE_DATE),
                                     UPDATED_AT = CURRENT_TIMESTAMP()
        WHEN NOT MATCHED THEN INSERT (NAME, VALUE_DATE) VALUES (s.NAME, s.VALUE_DATE)
    """, (day.isoformat(),))


# ------------------------------------------------------------------ cargas a bronze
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


def load_fx_rates(conn, source, start, end):
    fx_from = start - timedelta(days=FX_LOOKBACK_DAYS)
    rates = source.fx_rates(fx_from, end)
    if not rates:
        print(f"  fx-rates {fx_from} -> {end}: sin tipos publicados")
        return
    save_http_response(conn, "fx-rates", end, rates)
    print(f"  fx-rates {fx_from} -> {end}: {len(rates)} días con tipo")


def load_pos_b_exports(conn, source, start, end):
    for meta in source.list_exports(start, end):
        item = f"{meta['file']}#{meta['sha256']}"
        if already_loaded(conn, "pos-b", item):
            print(f"  {meta['file']}: ya cargado, se salta")
            continue
        content = source.download_export(meta)
        records = load_pos_b_export(conn, meta, content)
        log_load(conn, "pos-b", item, meta["export_date"], records)
        print(f"  {meta['file']}: {records} filas")


# ------------------------------------------------------------------ la carga completa
def load_range(start, end):
    """Integra [start, end]: bronze (API + Kafka), silver, gold, marca de agua y calidad."""
    conn = connect()
    source = SourceClient()
    try:
        # Lo último que el origen ha publicado es el día anterior a su reloj
        published_until = date.fromisoformat(source.clock()["as_of"]) - timedelta(days=1)
        if end > published_until:
            print(f"Aviso: el origen solo ha publicado hasta {published_until}; se integra lo disponible")

        load_store_snapshots(conn, source, start, end)
        load_control_totals(conn, source, start, end)
        load_fx_rates(conn, source, start, end)
        load_pos_b_exports(conn, source, start, end)
        ingest_kafka(conn)
        run_transforms(conn)
        save_watermark(conn, min(end, published_until))
        run_checks(conn)
    finally:
        conn.close()


# ------------------------------------------------------------------ comandos
def backfill(start, end):
    if start > end:
        raise SystemExit("FROM tiene que ser anterior o igual a TO")
    print(f"Backfill {start} -> {end}")
    load_range(start, end)


def run_day(day):
    """Integra lo publicado hasta `day`, recuperando los días que falten desde la última carga."""
    conn = connect()
    try:
        last = last_business_date(conn)
    finally:
        conn.close()
    start = day if last is None or last >= day else last + timedelta(days=1)
    print(f"Run-day {day} (desde {start})")
    load_range(start, day)


def transform():
    conn = connect()
    try:
        run_transforms(conn)
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["deploy", "backfill", "run-day", "transform"])
    parser.add_argument("--from", dest="date_from", type=date.fromisoformat)
    parser.add_argument("--to", dest="date_to", type=date.fromisoformat)
    parser.add_argument("--date", type=date.fromisoformat)
    args = parser.parse_args()
    if args.command == "deploy":
        deploy()
    elif args.command == "backfill":
        backfill(args.date_from, args.date_to)
    elif args.command == "run-day":
        run_day(args.date)
    elif args.command == "transform":
        transform()


if __name__ == "__main__":
    main()