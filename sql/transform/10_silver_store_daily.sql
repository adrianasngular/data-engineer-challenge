INSERT OVERWRITE INTO SILVER.STORE_DAILY
WITH snapshots AS (
    -- Desplegamos la lista "stores" de cada respuesta: una fila por tienda
    SELECT h.BUSINESS_DATE AS SNAPSHOT_DATE,
           s.value         AS STORE,
           h._LOADED_AT
    FROM BRONZE.HTTP_RESPONSES h,
         LATERAL FLATTEN(input => h.PAYLOAD:stores) s
    WHERE h.ENDPOINT = 'stores/snapshot'
)
SELECT SNAPSHOT_DATE,
       STORE:store_code::STRING,
       STORE:name::STRING,
       STORE:country_code::STRING,
       STORE:city::STRING,
       STORE:currency::STRING,
       STORE:timezone::STRING,
       STORE:pos_system::STRING,
       STORE:region::STRING,
       STORE:format::STRING,
       TRY_TO_DATE(STORE:opened_on::STRING)
FROM snapshots
-- Si un mismo día se hubiera cargado dos veces, nos quedamos con la carga más reciente
QUALIFY ROW_NUMBER() OVER (PARTITION BY SNAPSHOT_DATE, STORE:store_code::STRING
                           ORDER BY _LOADED_AT DESC) = 1;