-- 1) Desplegar las respuestas de /v1/fx-rates: una fila por día publicado y moneda
INSERT OVERWRITE INTO SILVER.FX_RATES
WITH rates AS (
    SELECT d.value:date::DATE                     AS RATE_DATE,
           c.key::STRING                          AS CURRENCY,
           TRY_TO_DECIMAL(c.value::STRING, 18, 6) AS UNITS_PER_EUR,
           h._LOADED_AT
    FROM BRONZE.HTTP_RESPONSES h,
         LATERAL FLATTEN(input => h.PAYLOAD) d,               -- cada día de la respuesta
         LATERAL FLATTEN(input => d.value:rates) c            -- cada moneda de ese día
    WHERE h.ENDPOINT = 'fx-rates'
)
SELECT RATE_DATE, CURRENCY, UNITS_PER_EUR
FROM rates
WHERE UNITS_PER_EUR > 0
-- Cada ejecución vuelve a guardar los tipos: nos quedamos con uno por día y moneda
QUALIFY ROW_NUMBER() OVER (PARTITION BY RATE_DATE, CURRENCY ORDER BY _LOADED_AT DESC) = 1;

-- 2) Un tipo para cada día del calendario
INSERT OVERWRITE INTO SILVER.FX_RATES_DAILY
WITH bounds AS (
    -- Desde el primer tipo publicado hasta el último día con foto de tiendas (último día de negocio cargado)
    SELECT (SELECT MIN(RATE_DATE) FROM SILVER.FX_RATES)                         AS FIRST_DAY,
           GREATEST((SELECT MAX(RATE_DATE) FROM SILVER.FX_RATES),
                    (SELECT MAX(SNAPSHOT_DATE) FROM SILVER.STORE_DAILY))       AS LAST_DAY
), calendar AS (
    -- Genera todos los días entre FIRST_DAY y LAST_DAY
    SELECT DATEADD(DAY, g.value::INT, b.FIRST_DAY) AS CALENDAR_DATE
    FROM bounds b,
         LATERAL FLATTEN(input => ARRAY_GENERATE_RANGE(0, DATEDIFF(DAY, b.FIRST_DAY, b.LAST_DAY) + 1)) g
), currencies AS (
    SELECT DISTINCT CURRENCY FROM SILVER.FX_RATES
), grid AS (
    -- Todas las combinaciones día x moneda, con el tipo si se publicó ese día (o NULL si no)
    SELECT cal.CALENDAR_DATE, cur.CURRENCY, r.UNITS_PER_EUR, r.RATE_DATE
    FROM calendar cal
    CROSS JOIN currencies cur
    LEFT JOIN SILVER.FX_RATES r
           ON r.RATE_DATE = cal.CALENDAR_DATE AND r.CURRENCY = cur.CURRENCY
)
SELECT CALENDAR_DATE, CURRENCY,
       -- Los huecos se rellenan con el último tipo publicado hasta ese día
       LAST_VALUE(UNITS_PER_EUR) IGNORE NULLS OVER (PARTITION BY CURRENCY ORDER BY CALENDAR_DATE
                                                   ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW),
       LAST_VALUE(RATE_DATE) IGNORE NULLS OVER (PARTITION BY CURRENCY ORDER BY CALENDAR_DATE
                                               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
FROM grid
UNION ALL
-- El euro no necesita tipo: 1 EUR = 1 EUR, todos los días
SELECT CALENDAR_DATE, 'EUR', 1, CALENDAR_DATE FROM calendar;

