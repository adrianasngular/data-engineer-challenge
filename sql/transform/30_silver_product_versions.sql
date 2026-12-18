INSERT OVERWRITE INTO SILVER.PRODUCT_VERSIONS
WITH events AS (
    -- Los mensajes del catálogo, leídos como JSON (los ilegibles quedan en NULL y se descartan)
    SELECT TRY_PARSE_JSON(RAW_VALUE) AS V, OFFSET_ID
    FROM BRONZE.KAFKA_MESSAGES
    WHERE TOPIC = 'catalog.products'
), parsed AS (
    SELECT V:sku::STRING                                                               AS SKU,
           V:seq::NUMBER                                                               AS SEQ,
           V:op::STRING                                                                AS OP,
           CONVERT_TIMEZONE('UTC', TRY_TO_TIMESTAMP_TZ(V:changed_at::STRING))::TIMESTAMP_NTZ AS CHANGED_AT_UTC,
           V:after:model_code::STRING                                  AS MODEL_CODE,
           V:after:model_name::STRING                                  AS MODEL_NAME,
           V:after:family::STRING                                      AS FAMILY,
           V:after:section::STRING                                     AS SECTION,
           V:after:color_code::STRING                                  AS COLOR_CODE,
           V:after:color_name::STRING                                  AS COLOR_NAME,
           V:after:size::STRING                                        AS SIZE,
           V:after:season::STRING                                      AS SEASON,
           TRY_TO_DECIMAL(V:after:list_price_eur::STRING, 12, 2)       AS LIST_PRICE_EUR,
           V:after:status::STRING                                      AS STATUS,
           OFFSET_ID
    FROM events
    WHERE V IS NOT NULL AND V:sku IS NOT NULL
), deduplicated AS (
    -- Trampa 1: el mismo cambio (mismo SKU y seq) puede llegar varias veces
    SELECT *
    FROM parsed
    WHERE CHANGED_AT_UTC IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY SKU, SEQ ORDER BY OFFSET_ID DESC) = 1
), carried AS (
    -- Trampa 2: ordenamos por changed_at (no por llegada).
    -- Trampa 3: en una baja los atributos vienen vacíos; se arrastran los del cambio anterior.
    SELECT SKU, SEQ, OP, CHANGED_AT_UTC,
           ROW_NUMBER() OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ)        AS VERSION_NO,
           LEAD(CHANGED_AT_UTC) OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ) AS NEXT_CHANGE,
           LAST_VALUE(MODEL_CODE) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS MODEL_CODE,
           LAST_VALUE(MODEL_NAME) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS MODEL_NAME,
           LAST_VALUE(FAMILY) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS FAMILY,
           LAST_VALUE(SECTION) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS SECTION,
           LAST_VALUE(COLOR_CODE) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS COLOR_CODE,
           LAST_VALUE(COLOR_NAME) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS COLOR_NAME,
           LAST_VALUE(SIZE) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS SIZE,
           LAST_VALUE(SEASON) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS SEASON,
           LAST_VALUE(LIST_PRICE_EUR) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS LIST_PRICE_EUR,
           LAST_VALUE(STATUS) IGNORE NULLS OVER (PARTITION BY SKU ORDER BY CHANGED_AT_UTC, SEQ
               ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS STATUS
    FROM deduplicated
)
SELECT SKU, SEQ, OP, VERSION_NO, CHANGED_AT_UTC,
       IFF(VERSION_NO = 1, '1900-01-01'::TIMESTAMP_NTZ, CHANGED_AT_UTC) AS VALID_FROM_UTC,
       COALESCE(NEXT_CHANGE, '9999-12-31'::TIMESTAMP_NTZ)              AS VALID_TO_UTC,
       NEXT_CHANGE IS NULL                                             AS IS_CURRENT,
       OP = 'D'                                                        AS IS_DELETED,
       MODEL_CODE, MODEL_NAME, FAMILY, SECTION, COLOR_CODE, COLOR_NAME, SIZE, SEASON, LIST_PRICE_EUR,
       IFF(OP = 'D', 'DISCONTINUED', STATUS)                           AS STATUS
FROM carried;