-- Bandeja de entrada para los ficheros que subimos con PUT.
CREATE STAGE IF NOT EXISTS BRONZE.LANDING
  COMMENT = 'Ficheros recibidos del origen antes de cargarlos en las tablas';

-- Cómo son los CSV del TPV antiguo.
CREATE OR REPLACE FILE FORMAT BRONZE.FF_POS_B_CSV
  TYPE = CSV
  FIELD_DELIMITER = ';'          -- columnas separadas por punto y coma
  SKIP_HEADER = 1                -- la primera línea es la cabecera, no un dato
  EMPTY_FIELD_AS_NULL = TRUE     -- un campo vacío se guarda como NULL (sin valor)
  COMPRESSION = AUTO;            -- detecta solo que viene en .gz

-- Ficheros con un JSON por línea (los lotes de mensajes de Kafka).
CREATE OR REPLACE FILE FORMAT BRONZE.FF_NDJSON
  TYPE = JSON
  COMPRESSION = AUTO;