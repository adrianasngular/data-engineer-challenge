-- ========================================================== DIMENSIONES
-- Calendario: una fila por día.
CREATE TABLE IF NOT EXISTS GOLD.DIM_DATE (
    DATE_KEY         NUMBER  NOT NULL,   -- AAAAMMDD, p. ej. 20261019
    CALENDAR_DATE    DATE    NOT NULL,
    YEAR             NUMBER,
    MONTH            NUMBER,
    MONTH_NAME       STRING,
    DAY_OF_MONTH     NUMBER,
    DAY_OF_WEEK_ISO  NUMBER,             -- 1 = lunes ... 7 = domingo
    DAY_NAME         STRING,
    ISO_WEEK         NUMBER,
    IS_WEEKEND       BOOLEAN
);

-- Tienda (SCD2): una fila por versión.
CREATE TABLE IF NOT EXISTS GOLD.DIM_STORE (
    STORE_SK      NUMBER  NOT NULL,      -- clave subrogada de la versión
    STORE_CODE    STRING  NOT NULL,
    STORE_NAME    STRING,
    COUNTRY_CODE  STRING,
    CITY          STRING,
    CURRENCY      STRING,
    TIMEZONE      STRING,
    POS_SYSTEM    STRING,
    REGION        STRING,
    STORE_FORMAT  STRING,
    VALID_FROM    DATE    NOT NULL,
    VALID_TO      DATE    NOT NULL,
    IS_CURRENT    BOOLEAN NOT NULL
);

-- Producto (SCD2): una fila por versión.
CREATE TABLE IF NOT EXISTS GOLD.DIM_PRODUCT (
    PRODUCT_SK      NUMBER        NOT NULL,
    SKU             STRING        NOT NULL,
    MODEL_CODE      STRING,
    MODEL_NAME      STRING,
    FAMILY          STRING,
    SECTION         STRING,
    COLOR_NAME      STRING,
    SIZE            STRING,
    LIST_PRICE_EUR  NUMBER(12, 2),
    STATUS          STRING,
    VALID_FROM_UTC  TIMESTAMP_NTZ NOT NULL,
    VALID_TO_UTC    TIMESTAMP_NTZ NOT NULL,
    IS_CURRENT      BOOLEAN       NOT NULL
);

-- ========================================================== HECHO
-- Una fila por línea de venta o devolución válida.
CREATE TABLE IF NOT EXISTS GOLD.FACT_SALES_LINE (
    TICKET_ID         STRING NOT NULL,
    LINE_NO           NUMBER NOT NULL,
    SOURCE_SYSTEM     STRING NOT NULL,
    DATE_KEY          NUMBER NOT NULL,      -- -> DIM_DATE
    STORE_SK          NUMBER NOT NULL,      -- -> DIM_STORE (versión vigente el día de negocio)
    PRODUCT_SK        NUMBER NOT NULL,      -- -> DIM_PRODUCT (versión vigente en el instante de la venta)
    BUSINESS_DATE     DATE   NOT NULL,
    STORE_CODE        STRING NOT NULL,
    SKU               STRING,
    LINE_TYPE         STRING NOT NULL,
    CHANNEL           STRING NOT NULL,
    SALE_TS_UTC       TIMESTAMP_NTZ,
    QUANTITY          NUMBER NOT NULL,
    NET_AMOUNT_LOCAL  NUMBER(18, 2) NOT NULL,
    CURRENCY          STRING NOT NULL,
    FX_UNITS_PER_EUR  NUMBER(18, 6),        -- tipo aplicado
    FX_RATE_DATE      DATE,                 -- de qué día es ese tipo
    NET_AMOUNT_EUR    NUMBER(18, 2)
);

-- El calendario no depende de los datos: se rellena aquí, de 2020 a 2035.
INSERT OVERWRITE INTO GOLD.DIM_DATE
WITH days AS (
    SELECT DATEADD(DAY, g.value::INT, '2020-01-01'::DATE) AS D
    FROM TABLE(FLATTEN(input => ARRAY_GENERATE_RANGE(0, DATEDIFF(DAY, '2020-01-01'::DATE, '2035-12-31'::DATE) + 1))) g
)
SELECT YEAR(D) * 10000 + MONTH(D) * 100 + DAY(D), D, YEAR(D), MONTH(D), MONTHNAME(D), DAY(D),
       DAYOFWEEKISO(D), DAYNAME(D), WEEKISO(D), DAYOFWEEKISO(D) IN (6, 7)
FROM days;

-- ========================================================== LA VISTA DEL CONTRATO
CREATE OR REPLACE VIEW GOLD.V_SALES_LINES AS
SELECT
    f.TICKET_ID,
    f.LINE_NO,
    f.LINE_TYPE,
    f.BUSINESS_DATE,
    f.STORE_CODE,
    s.REGION,              -- región de la tienda el día de la venta
    f.SKU,
    p.FAMILY,              -- familia del producto en el instante de la venta
    p.LIST_PRICE_EUR,      -- precio de tarifa en el instante de la venta
    f.CHANNEL,
    f.QUANTITY,
    f.NET_AMOUNT_LOCAL,
    f.CURRENCY,
    f.NET_AMOUNT_EUR,
    -- columnas extra (el contrato permite añadir, no quitar ni renombrar)
    f.SOURCE_SYSTEM,
    s.COUNTRY_CODE,
    p.MODEL_CODE,
    f.FX_UNITS_PER_EUR
FROM GOLD.FACT_SALES_LINE f
JOIN GOLD.DIM_STORE s ON s.STORE_SK = f.STORE_SK
JOIN GOLD.DIM_PRODUCT p ON p.PRODUCT_SK = f.PRODUCT_SK;

-- ========================================================== AGREGADOS PARA LA API
-- KPIs por tienda y día de negocio.
CREATE TABLE IF NOT EXISTS GOLD.AGG_STORE_DAILY (
    BUSINESS_DATE      DATE   NOT NULL,
    STORE_CODE         STRING NOT NULL,
    COUNTRY_CODE       STRING,
    CURRENCY           STRING,
    TICKETS            NUMBER,          -- tickets con al menos una línea de venta
    SALES_UNITS        NUMBER,
    SALES_NET_LOCAL    NUMBER(18, 2),
    SALES_NET_EUR      NUMBER(18, 2),
    RETURNS_UNITS      NUMBER,
    RETURNS_NET_LOCAL  NUMBER(18, 2),
    RETURNS_NET_EUR    NUMBER(18, 2)
);

-- Ventas (sin devoluciones) por modelo, país y día.
CREATE TABLE IF NOT EXISTS GOLD.AGG_MODEL_COUNTRY_DAILY (
    BUSINESS_DATE  DATE   NOT NULL,
    COUNTRY_CODE   STRING NOT NULL,
    MODEL_CODE     STRING NOT NULL,
    SALES_UNITS    NUMBER,
    SALES_NET_EUR  NUMBER(18, 2)
);

-- Modelo (todas sus tallas y colores) con su nombre y su familia ACTUAL.
CREATE TABLE IF NOT EXISTS GOLD.DIM_MODEL (
    MODEL_CODE      STRING NOT NULL,
    MODEL_NAME      STRING,
    CURRENT_FAMILY  STRING
);