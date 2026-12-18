-- 1) Una fila por ticket: su versión más alta
INSERT OVERWRITE INTO SILVER.POS_A_TICKETS
WITH messages AS (
    -- Cada mensaje de Kafka una sola vez (por si un lote se cargó dos veces en bronze)
    SELECT PARTITION_ID, OFFSET_ID, MSG_HEADERS, TRY_PARSE_JSON(RAW_VALUE) AS V
    FROM BRONZE.KAFKA_MESSAGES
    WHERE TOPIC = 'pos-a.tickets'
    QUALIFY ROW_NUMBER() OVER (PARTITION BY PARTITION_ID, OFFSET_ID ORDER BY _LOADED_AT DESC) = 1
), tickets AS (
    SELECT V:ticket_id::STRING                                                          AS TICKET_ID,
           COALESCE(V:version::NUMBER, 1)                                               AS TICKET_VERSION,
           MSG_HEADERS:"schema-version"::STRING                                         AS SCHEMA_VERSION,
           V:store_code::STRING                                                         AS STORE_CODE,
           V:ticket_type::STRING                                                        AS TICKET_TYPE,
           CONVERT_TIMEZONE('UTC', TRY_TO_TIMESTAMP_TZ(V:ts::STRING))::TIMESTAMP_NTZ          AS TS_UTC,
           V:currency::STRING                                                           AS CURRENCY,
           COALESCE(V:channel::STRING, 'STORE')                                         AS CHANNEL,
           V:original_ticket_id::STRING                                                 AS ORIGINAL_TICKET_ID,
           CONVERT_TIMEZONE('UTC', TRY_TO_TIMESTAMP_TZ(V:exported_at::STRING))::TIMESTAMP_NTZ AS EXPORTED_AT_UTC,
           V:lines                                                                      AS LINES,
           PARTITION_ID, OFFSET_ID
    FROM messages
    -- Solo tickets de verdad: JSON válido, con ticket_id y con lista de líneas
    WHERE V IS NOT NULL AND V:ticket_id IS NOT NULL AND IS_ARRAY(V:lines)
)
SELECT TICKET_ID, TICKET_VERSION, SCHEMA_VERSION, STORE_CODE, TICKET_TYPE, TS_UTC, CURRENCY, CHANNEL,
       ORIGINAL_TICKET_ID, EXPORTED_AT_UTC, LINES, PARTITION_ID, OFFSET_ID,
       COUNT(*) OVER (PARTITION BY TICKET_ID) AS MESSAGES_SEEN
FROM tickets
-- Gana la versión más alta; a igual versión, la exportación más reciente
QUALIFY ROW_NUMBER() OVER (PARTITION BY TICKET_ID
                           ORDER BY TICKET_VERSION DESC, EXPORTED_AT_UTC DESC, OFFSET_ID DESC) = 1;

-- 2) Los mensajes descartados, con el motivo
INSERT OVERWRITE INTO SILVER.REJECTED_MESSAGES
WITH messages AS (
    SELECT TOPIC, PARTITION_ID, OFFSET_ID, RAW_VALUE, TRY_PARSE_JSON(RAW_VALUE) AS V
    FROM BRONZE.KAFKA_MESSAGES
    WHERE TOPIC = 'pos-a.tickets'
    QUALIFY ROW_NUMBER() OVER (PARTITION BY PARTITION_ID, OFFSET_ID ORDER BY _LOADED_AT DESC) = 1
)
SELECT TOPIC, PARTITION_ID, OFFSET_ID,
       CASE WHEN V IS NULL                    THEN 'INVALID_JSON'
            WHEN V:type::STRING = 'HEARTBEAT' THEN 'HEARTBEAT'
            ELSE 'MISSING_FIELDS' END         AS REASON,
       LEFT(RAW_VALUE, 2000)
FROM messages
WHERE V IS NULL OR V:ticket_id IS NULL OR NOT IS_ARRAY(V:lines);