"""Escritura en la capa bronze y en el registro de cargas."""
import json


def already_loaded(conn, source, item):
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM OPS.LOAD_LOG WHERE SOURCE = %s AND ITEM = %s LIMIT 1", (source, item))
    return cur.fetchone() is not None


def log_load(conn, source, item, item_date, records):
    conn.cursor().execute(
        "INSERT INTO OPS.LOAD_LOG (SOURCE, ITEM, ITEM_DATE, RECORDS) VALUES (%s, %s, %s, %s)",
        (source, item, item_date, records),
    )


def save_http_response(conn, endpoint, business_date, payload):
    """Guarda una respuesta JSON de la API, tal cual, en BRONZE.HTTP_RESPONSES."""
    conn.cursor().execute(
        "INSERT INTO BRONZE.HTTP_RESPONSES (ENDPOINT, BUSINESS_DATE, PAYLOAD) "
        "SELECT %s, %s, PARSE_JSON(%s)",
        (endpoint, business_date, json.dumps(payload)),
    )