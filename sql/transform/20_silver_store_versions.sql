INSERT OVERWRITE INTO SILVER.STORE_VERSIONS
WITH with_hash AS (
    -- Paso 1: una "huella" de todos los atributos de la tienda ese día
    SELECT d.*,
           HASH(STORE_NAME, COUNTRY_CODE, CITY, CURRENCY, TIMEZONE, POS_SYSTEM,
                REGION, STORE_FORMAT, OPENED_ON) AS ATTR_HASH
    FROM SILVER.STORE_DAILY d
), flagged AS (
    -- Paso 2: 1 si la huella cambia respecto al día anterior de la misma tienda (o es el primer día)
    SELECT *,
           IFF(ATTR_HASH = LAG(ATTR_HASH) OVER (PARTITION BY STORE_CODE ORDER BY SNAPSHOT_DATE), 0, 1)
               AS IS_NEW_VERSION
    FROM with_hash
), numbered AS (
    -- Paso 3: suma acumulada de los cambios = número de versión de cada día
    SELECT *,
           SUM(IS_NEW_VERSION) OVER (PARTITION BY STORE_CODE ORDER BY SNAPSHOT_DATE
                                     ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS VERSION_NO
    FROM flagged
), versions AS (
    -- Paso 4: una fila por tienda y versión
    SELECT STORE_CODE, VERSION_NO,
           MIN(SNAPSHOT_DATE) AS FIRST_SEEN,
           MAX(SNAPSHOT_DATE) AS LAST_SEEN,
           ANY_VALUE(STORE_NAME)   AS STORE_NAME,
           ANY_VALUE(COUNTRY_CODE) AS COUNTRY_CODE,
           ANY_VALUE(CITY)         AS CITY,
           ANY_VALUE(CURRENCY)     AS CURRENCY,
           ANY_VALUE(TIMEZONE)     AS TIMEZONE,
           ANY_VALUE(POS_SYSTEM)   AS POS_SYSTEM,
           ANY_VALUE(REGION)       AS REGION,
           ANY_VALUE(STORE_FORMAT) AS STORE_FORMAT,
           ANY_VALUE(OPENED_ON)    AS OPENED_ON
    FROM numbered
    GROUP BY STORE_CODE, VERSION_NO
)
SELECT STORE_CODE,
       VERSION_NO,
       -- La primera versión vale "desde siempre": cubre ventas anteriores a la primera foto
       IFF(VERSION_NO = 1, '1900-01-01'::DATE, FIRST_SEEN)                         AS VALID_FROM,
       -- Termina el día antes de que empiece la siguiente versión; la última no termina nunca
       COALESCE(DATEADD(DAY, -1, LEAD(FIRST_SEEN) OVER (PARTITION BY STORE_CODE ORDER BY VERSION_NO)),
                '9999-12-31'::DATE)                                               AS VALID_TO,
       LEAD(FIRST_SEEN) OVER (PARTITION BY STORE_CODE ORDER BY VERSION_NO) IS NULL AS IS_CURRENT,
       STORE_NAME, COUNTRY_CODE, CITY, CURRENCY, TIMEZONE, POS_SYSTEM, REGION, STORE_FORMAT, OPENED_ON,
       FIRST_SEEN, LAST_SEEN
FROM versions;