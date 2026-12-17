-- Qué se ha cargado ya desde el origen. Permite relanzar el pipeline sin duplicar datos.
CREATE TABLE IF NOT EXISTS OPS.LOAD_LOG (
    SOURCE     STRING NOT NULL,     -- de qué fuente: 'stores', 'control', 'pos-b'...
    ITEM       STRING NOT NULL,     -- qué elemento: 'stores/snapshot/2026-10-01'
    ITEM_DATE  DATE,
    RECORDS    NUMBER,              -- cuántos registros traía
    LOADED_AT  TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);