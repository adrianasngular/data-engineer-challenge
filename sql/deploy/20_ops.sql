-- Qué se ha cargado ya desde el origen. Permite relanzar el pipeline sin duplicar datos.
CREATE TABLE IF NOT EXISTS OPS.LOAD_LOG (
    SOURCE     STRING NOT NULL,     -- de qué fuente: 'stores', 'control', 'pos-b'...
    ITEM       STRING NOT NULL,     -- qué elemento: 'stores/snapshot/2026-10-01'
    ITEM_DATE  DATE,
    RECORDS    NUMBER,              -- cuántos registros traía
    LOADED_AT  TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Siguiente offset a leer de cada partición de cada topic (el "marcapáginas" de Kafka).
CREATE TABLE IF NOT EXISTS OPS.KAFKA_OFFSETS (
    TOPIC         STRING NOT NULL,
    PARTITION_ID  NUMBER NOT NULL,
    NEXT_OFFSET   NUMBER NOT NULL,
    UPDATED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Marcas de agua del pipeline. LAST_BUSINESS_DATE = último día de negocio integrado.
CREATE TABLE IF NOT EXISTS OPS.WATERMARKS (
    NAME        STRING NOT NULL,
    VALUE_DATE  DATE,
    UPDATED_AT  TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Resultado de las comprobaciones de calidad de cada carga.
CREATE TABLE IF NOT EXISTS OPS.DQ_RESULTS (
    CHECK_NAME  STRING  NOT NULL,
    PASSED      BOOLEAN NOT NULL,
    OBSERVED    NUMBER,           -- cuántas filas incumplen (0 = todo bien)
    DETAIL      STRING,
    CHECKED_AT  TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);