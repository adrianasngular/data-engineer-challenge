"""Escritura en la capa bronze y en el registro de cargas."""
import gzip
import hashlib
import json
import tempfile
from pathlib import Path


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


POS_B_COLUMNS = ["ticket_id", "line_no", "store_code", "local_datetime", "sku", "qty", "unit_price",
                 "discount", "gross_amount", "net_amount", "tax_amount", "currency", "loyalty_email"]


def hash_email(email):
    """Huella irreversible del email (dato personal). Vacío si no hay email."""
    email = email.strip().lower()
    return hashlib.sha256(email.encode("utf-8")).hexdigest() if email else ""


def load_pos_b_export(conn, meta, content):
    """Comprueba un CSV del TPV antiguo, protege el email, lo sube al stage y lo carga en bronze."""
    # 1. Comprobaciones antes de cargar
    lines = gzip.decompress(content).decode("utf-8").splitlines()
    header = lines[0].split(";")
    if header != POS_B_COLUMNS:
        raise ValueError(f"{meta['file']}: columnas inesperadas {header}")
    records = len(lines) - 1
    if records != meta["records"]:
        raise ValueError(f"{meta['file']}: {records} filas, el origen anuncia {meta['records']}")

    # 2. Proteger el email y guardar el fichero en una carpeta temporal
    rows = [lines[0]]
    for line in lines[1:]:
        columns = line.split(";")
        columns[12] = hash_email(columns[12])
        rows.append(";".join(columns))
    tmp_path = Path(tempfile.mkdtemp()) / meta["file"]
    tmp_path.write_bytes(gzip.compress(("\n".join(rows) + "\n").encode("utf-8")))

    # 3. Subirlo al stage y cargarlo en la tabla
    cur = conn.cursor()
    cur.execute(f"PUT 'file://{tmp_path}' @BRONZE.LANDING/pos-b/ AUTO_COMPRESS=FALSE OVERWRITE=TRUE")
    cur.execute(f"""
        COPY INTO BRONZE.POS_B_LINES_RAW (
            TICKET_ID, LINE_NO, STORE_CODE, LOCAL_DATETIME, SKU, QTY, UNIT_PRICE, DISCOUNT,
            GROSS_AMOUNT, NET_AMOUNT, TAX_AMOUNT, CURRENCY, LOYALTY_EMAIL_SHA256,
            EXPORT_DATE, SOURCE_FILE, SOURCE_ROW, _LOADED_AT)
        FROM (
            SELECT $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13,
                   '{meta["export_date"]}'::DATE,
                   METADATA$FILENAME,
                   METADATA$FILE_ROW_NUMBER,
                   METADATA$START_SCAN_TIME::TIMESTAMP_NTZ
            FROM @BRONZE.LANDING/pos-b/
        )
        FILES = ('{meta["file"]}')
        FILE_FORMAT = (FORMAT_NAME = 'BRONZE.FF_POS_B_CSV')
    """)
    tmp_path.unlink()
    return records