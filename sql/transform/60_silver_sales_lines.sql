INSERT OVERWRITE INTO SILVER.SALES_LINES
WITH stores AS (
    -- Zona horaria de cada tienda (no cambia con el tiempo: usamos la versión actual)
    SELECT STORE_CODE, TIMEZONE FROM SILVER.STORE_VERSIONS WHERE IS_CURRENT
),

-- ================================================================== TPV NUEVO (Kafka)
pos_a_lines AS (
    -- Desplegamos la lista de líneas de cada ticket: una fila por línea
    SELECT t.TICKET_ID, t.TICKET_VERSION, t.STORE_CODE, t.TS_UTC, t.CHANNEL, t.CURRENCY,
           l.value:line_no::NUMBER                             AS LINE_NO,
           l.value:sku::STRING                                 AS SKU,
           TRY_TO_NUMBER(l.value:qty::STRING)                  AS QTY,
           TRY_TO_DECIMAL(l.value:gross_amount::STRING, 18, 2) AS GROSS,  -- vale para "43.46" y para 43.46
           TRY_TO_DECIMAL(l.value:net_amount::STRING, 18, 2)   AS NET
    FROM SILVER.POS_A_TICKETS t,
         LATERAL FLATTEN(input => t.LINES) l
), pos_a AS (
    SELECT 'pos-a'                                   AS SOURCE_SYSTEM,
           a.TICKET_ID, a.LINE_NO, a.TICKET_VERSION, a.STORE_CODE,
           a.TS_UTC                                  AS SALE_TS_UTC,
           -- De UTC a la hora local de la tienda
           IFF(s.TIMEZONE IS NULL, NULL, CONVERT_TIMEZONE('UTC', s.TIMEZONE, a.TS_UTC)) AS SALE_TS_LOCAL,
           a.CHANNEL, a.SKU, a.QTY, a.GROSS, a.NET, a.CURRENCY,
           FALSE                                     AS AMOUNTS_SWAPPED,
           s.STORE_CODE IS NOT NULL                  AS STORE_KNOWN
    FROM pos_a_lines a
    LEFT JOIN stores s ON s.STORE_CODE = a.STORE_CODE
),

-- ================================================================== TPV ANTIGUO (CSV)
pos_b_latest AS (
    -- Una línea repetida en varios ficheros: nos quedamos con la del fichero más reciente
    SELECT *
    FROM BRONZE.POS_B_LINES_RAW
    QUALIFY ROW_NUMBER() OVER (PARTITION BY TICKET_ID, LINE_NO ORDER BY EXPORT_DATE DESC, _LOADED_AT DESC) = 1
), pos_b_typed AS (
    SELECT TICKET_ID, TRY_TO_NUMBER(LINE_NO) AS LINE_NO, STORE_CODE, SKU, CURRENCY,
           TRY_TO_TIMESTAMP_NTZ(LOCAL_DATETIME, 'YYYY-MM-DD HH24:MI:SS') AS LOCAL_TS,
           TRY_TO_NUMBER(QTY)                 AS QTY,
           SILVER.PARSE_AMOUNT(GROSS_AMOUNT)  AS GROSS_RAW,
           SILVER.PARSE_AMOUNT(NET_AMOUNT)    AS NET_RAW
    FROM pos_b_latest
), pos_b AS (
    SELECT 'pos-b'                                   AS SOURCE_SYSTEM,
           b.TICKET_ID, b.LINE_NO,
           1                                         AS TICKET_VERSION,
           b.STORE_CODE,
           -- De la hora local de la tienda a UTC
           IFF(s.TIMEZONE IS NULL, NULL, CONVERT_TIMEZONE(s.TIMEZONE, 'UTC', b.LOCAL_TS)) AS SALE_TS_UTC,
           b.LOCAL_TS                                AS SALE_TS_LOCAL,
           'STORE'                                   AS CHANNEL,
           b.SKU, b.QTY,
           -- Si el "neto" es mayor que el "bruto", vienen intercambiados: se corrigen
           IFF(ABS(b.NET_RAW) > ABS(b.GROSS_RAW), b.NET_RAW, b.GROSS_RAW) AS GROSS,
           IFF(ABS(b.NET_RAW) > ABS(b.GROSS_RAW), b.GROSS_RAW, b.NET_RAW) AS NET,
           b.CURRENCY,
           COALESCE(ABS(b.NET_RAW) > ABS(b.GROSS_RAW), FALSE)             AS AMOUNTS_SWAPPED,
           s.STORE_CODE IS NOT NULL                  AS STORE_KNOWN
    FROM pos_b_typed b
    LEFT JOIN stores s ON s.STORE_CODE = b.STORE_CODE
),

-- ================================================================== LOS DOS JUNTOS
unioned AS (
    SELECT * FROM pos_a
    UNION ALL
    SELECT * FROM pos_b
)
SELECT SOURCE_SYSTEM, TICKET_ID, LINE_NO, TICKET_VERSION, STORE_CODE, SALE_TS_UTC, SALE_TS_LOCAL,
       SALE_TS_LOCAL::DATE                               AS BUSINESS_DATE,
       CHANNEL, SKU,
       QTY                                               AS QTY_SIGNED,
       IFF(QTY < 0, 'RETURN', 'SALE')                    AS LINE_TYPE,
       ABS(QTY)                                          AS QUANTITY,
       ABS(GROSS)                                        AS GROSS_AMOUNT_LOCAL,
       ABS(NET)                                          AS NET_AMOUNT_LOCAL,
       CURRENCY, AMOUNTS_SWAPPED,
       CASE WHEN NOT STORE_KNOWN                                         THEN 'REJECTED_UNKNOWN_STORE'
            WHEN LINE_NO IS NULL OR SKU IS NULL OR QTY IS NULL
                 OR NET IS NULL OR SALE_TS_LOCAL IS NULL                 THEN 'REJECTED_INVALID'
            WHEN QTY = 0                                                 THEN 'EXCLUDED_VOID_LINE'
            ELSE 'VALID' END                             AS DQ_STATUS
FROM unioned;