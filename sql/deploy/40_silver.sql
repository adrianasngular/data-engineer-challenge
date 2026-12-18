-- Foto diaria de tiendas: una fila por tienda y día publicado.
CREATE TABLE IF NOT EXISTS SILVER.STORE_DAILY (
    SNAPSHOT_DATE  DATE   NOT NULL,
    STORE_CODE     STRING NOT NULL,
    STORE_NAME     STRING,
    COUNTRY_CODE   STRING,
    CITY           STRING,
    CURRENCY       STRING,
    TIMEZONE       STRING,
    POS_SYSTEM     STRING,
    REGION         STRING,
    STORE_FORMAT   STRING,
    OPENED_ON      DATE
);

-- Historial de tiendas (SCD tipo 2): una fila por cada periodo con los mismos atributos.
CREATE TABLE IF NOT EXISTS SILVER.STORE_VERSIONS (
    STORE_CODE    STRING  NOT NULL,
    VERSION_NO    NUMBER  NOT NULL,
    VALID_FROM    DATE    NOT NULL,     -- primer día de esta versión
    VALID_TO      DATE    NOT NULL,     -- último día de esta versión (9999-12-31 si sigue vigente)
    IS_CURRENT    BOOLEAN NOT NULL,     -- ¿es la versión actual?
    STORE_NAME    STRING,
    COUNTRY_CODE  STRING,
    CITY          STRING,
    CURRENCY      STRING,
    TIMEZONE      STRING,
    POS_SYSTEM    STRING,
    REGION        STRING,
    STORE_FORMAT  STRING,
    OPENED_ON     DATE,
    FIRST_SEEN    DATE,                 -- primer día en que la vimos así en las fotos
    LAST_SEEN     DATE                  -- último día en que la vimos así
);

-- Historial de productos (SCD tipo 2) a partir del CDC del catálogo. Una fila por cambio.
CREATE TABLE IF NOT EXISTS SILVER.PRODUCT_VERSIONS (
    SKU             STRING        NOT NULL,
    SEQ             NUMBER,
    OP              STRING,                -- I (alta), U (modificación), D (baja)
    VERSION_NO      NUMBER        NOT NULL,
    CHANGED_AT_UTC  TIMESTAMP_NTZ NOT NULL,
    VALID_FROM_UTC  TIMESTAMP_NTZ NOT NULL,
    VALID_TO_UTC    TIMESTAMP_NTZ NOT NULL,  -- la versión vale hasta JUSTO ANTES de este instante
    IS_CURRENT      BOOLEAN       NOT NULL,
    IS_DELETED      BOOLEAN       NOT NULL,
    MODEL_CODE      STRING,
    MODEL_NAME      STRING,
    FAMILY          STRING,
    SECTION         STRING,
    COLOR_CODE      STRING,
    COLOR_NAME      STRING,
    SIZE            STRING,
    SEASON          STRING,
    LIST_PRICE_EUR  NUMBER(12, 2),
    STATUS          STRING
);

-- Tipos de cambio tal como se publicaron (solo días laborables). Unidades de moneda por 1 EUR.
CREATE TABLE IF NOT EXISTS SILVER.FX_RATES (
    RATE_DATE      DATE          NOT NULL,
    CURRENCY       STRING        NOT NULL,
    UNITS_PER_EUR  NUMBER(18, 6) NOT NULL
);

-- Tipo vigente para cada día natural: fines de semana y festivos heredan el último publicado.
CREATE TABLE IF NOT EXISTS SILVER.FX_RATES_DAILY (
    CALENDAR_DATE  DATE   NOT NULL,
    CURRENCY       STRING NOT NULL,
    UNITS_PER_EUR  NUMBER(18, 6),
    RATE_DATE      DATE              -- de qué día es el tipo aplicado (para poder auditarlo)
);

-- Tickets del TPV nuevo: una fila por ticket, con su versión más alta. Las líneas se guardan en JSON.
CREATE TABLE IF NOT EXISTS SILVER.POS_A_TICKETS (
    TICKET_ID           STRING NOT NULL,
    TICKET_VERSION      NUMBER NOT NULL,
    SCHEMA_VERSION      STRING,
    STORE_CODE          STRING,
    TICKET_TYPE         STRING,
    TS_UTC              TIMESTAMP_NTZ,      -- instante de la venta, en UTC
    CURRENCY            STRING,
    CHANNEL             STRING,
    ORIGINAL_TICKET_ID  STRING,
    EXPORTED_AT_UTC     TIMESTAMP_NTZ,
    LINES               VARIANT,            -- la lista de líneas tal cual; se despliega en el paso 2
    KAFKA_PARTITION     NUMBER,             -- linaje: de qué mensaje sale esta versión
    KAFKA_OFFSET        NUMBER,
    MESSAGES_SEEN       NUMBER              -- cuántos mensajes llegaron de este ticket
);

-- Mensajes de Kafka que no se han podido usar, con el motivo.
CREATE TABLE IF NOT EXISTS SILVER.REJECTED_MESSAGES (
    TOPIC         STRING,
    PARTITION_ID  NUMBER,
    OFFSET_ID     NUMBER,
    REASON        STRING,
    RAW_VALUE     STRING
);

-- Convierte importes del TPV antiguo a número: admite "12,95", "1.234,56" y "68.99".
CREATE OR REPLACE FUNCTION SILVER.PARSE_AMOUNT(S STRING)
  RETURNS NUMBER(18, 2)
AS
$$
  TRY_TO_DECIMAL(IFF(CONTAINS(S, ','), REPLACE(REPLACE(S, '.', ''), ',', '.'), S), 18, 2)
$$;

-- Líneas de venta y devolución de ambos TPV, en un único formato.
CREATE TABLE IF NOT EXISTS SILVER.SALES_LINES (
    SOURCE_SYSTEM       STRING NOT NULL,   -- pos-a | pos-b
    TICKET_ID           STRING NOT NULL,
    LINE_NO             NUMBER,
    TICKET_VERSION      NUMBER,
    STORE_CODE          STRING,
    SALE_TS_UTC         TIMESTAMP_NTZ,     -- instante de la venta en UTC
    SALE_TS_LOCAL       TIMESTAMP_NTZ,     -- el mismo instante en hora local de la tienda
    BUSINESS_DATE       DATE,              -- día de negocio = fecha local
    CHANNEL             STRING,
    SKU                 STRING,
    QTY_SIGNED          NUMBER,            -- cantidad original, con su signo
    LINE_TYPE           STRING,            -- SALE | RETURN
    QUANTITY            NUMBER,            -- cantidad en positivo
    GROSS_AMOUNT_LOCAL  NUMBER(18, 2),
    NET_AMOUNT_LOCAL    NUMBER(18, 2),     -- importe neto en positivo y en moneda local
    CURRENCY            STRING,
    AMOUNTS_SWAPPED     BOOLEAN,           -- ¿se corrigió el bruto/neto intercambiado?
    DQ_STATUS           STRING NOT NULL    -- VALID | EXCLUDED_VOID_LINE | REJECTED_UNKNOWN_STORE | REJECTED_INVALID
);