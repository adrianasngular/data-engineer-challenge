-- Mensajes de Kafka (tickets y catálogo), tal cual. RAW_VALUE es texto para que quepan también los corruptos.
CREATE TABLE IF NOT EXISTS BRONZE.KAFKA_MESSAGES (
    TOPIC         STRING NOT NULL,
    PARTITION_ID  NUMBER NOT NULL,
    OFFSET_ID     NUMBER NOT NULL,
    MSG_KEY       STRING,
    MSG_HEADERS   VARIANT,
    RAW_VALUE     STRING,
    _LOADED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Filas de los CSV del TPV antiguo. Todo como texto: la interpretación se hace en silver.
CREATE TABLE IF NOT EXISTS BRONZE.POS_B_LINES_RAW (
    TICKET_ID             STRING,
    LINE_NO               STRING,
    STORE_CODE            STRING,
    LOCAL_DATETIME        STRING,
    SKU                   STRING,
    QTY                   STRING,
    UNIT_PRICE            STRING,
    DISCOUNT              STRING,
    GROSS_AMOUNT          STRING,
    NET_AMOUNT            STRING,
    TAX_AMOUNT            STRING,
    CURRENCY              STRING,
    LOYALTY_EMAIL_SHA256  STRING,          -- dato personal: solo guardamos su huella (hash)
    EXPORT_DATE           DATE,
    SOURCE_FILE           STRING,
    SOURCE_ROW            NUMBER,
    _LOADED_AT            TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Respuestas JSON de la API: fotos de tiendas, tipos de cambio y totales de control.
CREATE TABLE IF NOT EXISTS BRONZE.HTTP_RESPONSES (
    ENDPOINT       STRING NOT NULL,
    BUSINESS_DATE  DATE,
    PAYLOAD        VARIANT,
    _LOADED_AT     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);