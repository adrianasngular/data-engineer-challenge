# Retail Sales Lakehouse

Pipeline medallón en Snowflake, procesamiento de eventos en Kafka, API de KPIs, dashboard y servidor MCP para
una cadena de moda con tiendas en España, Francia, Portugal, Reino Unido y México.

El enunciado original está en [`docs/enuncnadiado.md`](docs/enunciado.md).

## Resumen

| Pieza | Comando | Cómo se ha comprobado |
|---|---|---|
| Pipeline bronze → silver → gold (estrella) | `make deploy`, `make backfill`, `make run-day` | Reconciliación con los totales de control del origen: **1.608 de 1.608** tienda-días cuadran |
| Vista `GOLD.V_SALES_LINES` | — | 488.010 líneas, sin duplicados ni campos vacíos; selfcheck del kit 14/14 |
| Procesamiento de eventos → `sales.enriched` | `make stream` | El topic coincide campo a campo con la vista en las **338.413** líneas de pos-a |
| API de KPIs en `:5000` | `make api` | Test de carga k6 del kit: **p95 de 65 ms** con hasta 150 usuarios a la vez y 0 errores en 202.058 peticiones |
| Dashboard en `:8080` | `make web` | React + nginx en Docker; revisión manual de casos límite |
| Servidor MCP en `:7000/mcp` (opcional) | `make mcp` | Las 4 herramientas devuelven el mismo JSON que la API |
| Tests | `make test` | 51 tests (reglas del stream, datos de referencia, enricher y API) |

```mermaid
flowchart LR
    subgraph Origen
      H[API HTTP :3001<br/>tiendas, pos-b, FX, totales]
      K[[Kafka<br/>pos-a.tickets<br/>catalog.products]]
    end
    subgraph Snowflake
      B[(Bronze<br/>tal cual)] --> S[(Silver<br/>reglas)] --> G[(Gold<br/>estrella + agregados)]
    end
    H --> B
    K --> B
    K --> E[Stream en Python] --> O[[sales.enriched]]
    H -. tiendas y FX .-> E
    G --> A[API :5000<br/>datos en memoria]
    A --> W[Dashboard :8080]
    A --> M[MCP :7000]
```

## Cómo se ejecuta

Requisitos: Docker, Python 3.12 y `make`. No hay pasos manuales: el primer comando que lo necesita crea el
entorno virtual `.venv` e instala las dependencias (versiones fijadas en `requirements.txt` y
`requirements-dev.txt`). Si cambian esos ficheros, se reinstala solo.

```bash
cp .env.example .env          # rellenar la conexión a Snowflake (autenticación por par de claves)
make source                   # solo en local: levanta el origen y Kafka del kit

make deploy                   # crea o actualiza los objetos en Snowflake (idempotente)
make stream                   # procesamiento de eventos en segundo plano
make backfill FROM=2026-10-01 TO=2026-11-10
make run-day DATE=2026-11-11  # integra lo publicado hasta DATE (incluido)
make test

make api                      # API en :5000, en segundo plano
make web                      # dashboard en :8080 (Docker)
make mcp                      # servidor MCP en :7000/mcp
make stop                     # para la API, el stream, el MCP y el dashboard
```

La configuración llega solo por variables de entorno (`.env`): conexión a Snowflake, `SOURCE_BASE_URL` y
`KAFKA_BOOTSTRAP_SERVERS`. El código no crea bases de datos, warehouses, usuarios ni roles: solo esquemas y
objetos dentro de la base de datos que recibe.

Los procesos en segundo plano guardan su PID y su log en `.run/` (`.run/api.log`, `.run/stream.log`,
`.run/mcp.log`). `make stop` los para con SIGTERM, y el stream termina el lote en curso antes de salir.

Otros comandos útiles:

| Comando | Para qué |
|---|---|
| `make dev` | Dashboard en modo desarrollo (Vite en `:5173`, recarga al guardar) |
| `make install` | Prepara el `.venv` a mano (los demás comandos lo hacen solos) |
| `.venv/bin/python -m tools.check_api_vs_snowflake` | Compara la API con SQL directo sobre la vista |
| `.venv/bin/python -m tools.check_stream_vs_snowflake` | Compara `sales.enriched` con la vista |
| `.venv/bin/python tools/perf_api.py` | p50 / p95 / máximo de la API por endpoint |
| `.venv/bin/python -m tools.try_mcp` | Llama a las herramientas MCP como lo haría un asistente |

Notas para macOS con Rancher Desktop:
- El test de carga necesita la IP del Mac vista desde Docker: `make load-test TARGET_URL=http://192.168.5.2:5000`.
  En Linux no hace falta.
- Por la misma razón, `make web` solo añade `--add-host=host.docker.internal:host-gateway` en Linux.

## Estructura del repositorio

```
retail/
  snowflake_db.py      conexión con par de claves, sesión en UTC
  source_api.py        cliente del origen: reintentos con backoff, 429 con Retry-After, 404 = no publicado
  bronze.py            carga de ficheros pos-b y respuestas HTTP (PUT + COPY INTO)
  kafka_ingest.py      Kafka → bronze, con los offsets guardados en Snowflake
  pipeline.py          deploy / backfill / run-day / transform
  quality.py           checks de calidad al final de cada carga
  api.py, api_data.py  API de KPIs y sus datos en memoria
  stream/              procesamiento de eventos (rules, reference, enricher, runner)
  mcp_server.py        servidor MCP
sql/deploy/            DDL de esquemas, tablas, stage, vistas (idempotente)
sql/transform/         transformaciones silver y gold, en orden
web/                   dashboard (React + Vite, servido por nginx)
tests/                 tests con pytest
tools/                 scripts de comprobación y de rendimiento
explore/               scripts de exploración del origen y HALLAZGOS.md
```

## Decisiones y por qué

### Explorar antes de construir

Antes de escribir el pipeline exploré cada fuente con scripts (`explore/`) y apunté lo encontrado en
`explore/HALLAZGOS.md`. Cada problema de los datos tiene su regla, y la mayoría también un test:

| Problema en el origen | Regla |
|---|---|
| Mensajes corruptos o inválidos (JSON truncado, HTML de error, `PING`, bytes basura) y `HEARTBEAT` | Se guardan en bronze tal cual y se separan en silver (`REJECTED_MESSAGES`); el stream los descarta |
| Reenvíos idénticos y versiones v2 corregidas; a veces la v1 llega después | Vale la versión más alta y, a igualdad, la exportación más reciente |
| Tres versiones de esquema: v1 sin `channel`, v3 con importes como texto | `channel` por defecto `STORE`; texto convertido a número |
| Tienda de pruebas `XX-TST-999` | Se excluye |
| Líneas con cantidad 0 (anuladas) | No cuentan; un ticket solo cuenta si tiene alguna línea de venta |
| Devoluciones con cantidad e importe negativos | En positivo con `LINE_TYPE = RETURN` |
| Hora en UTC, tiendas en cinco zonas horarias | Día de negocio = fecha local de la tienda |
| pos-b: coma decimal en PT y punto en GB | Función `SILVER.PARSE_AMOUNT` |
| pos-b: duplicados entre ficheros y filas que llegan tarde | Se conserva la fila de la última exportación |
| pos-b: bruto y neto intercambiados desde el 12 de octubre | Si el neto supera al bruto, se intercambian fila a fila (el impuesto no puede ser negativo) |
| Catálogo: eventos repetidos, fuera de orden y bajas sin datos | Orden por `changed_at`, deduplicación por `seq` y arrastre de los últimos atributos |
| Ventas anteriores al alta del producto | La primera versión del producto se extiende hacia atrás |
| Tiendas que cambian de región o de formato; una abre a mitad de periodo | Historia de tiendas (SCD2) |
| Tipos de cambio solo en días laborables, y un festivo | Se usa el último tipo publicado en o antes del día de negocio |
| Email de fidelización (dato personal) | Se guarda solo como hash SHA-256; nunca en claro |

### Medallón en Snowflake

- **Bronze** guarda lo que llegó, sin limpiar: mensajes de Kafka con su topic, partición y offset; filas de los
  CSV con su fichero y número de fila; respuestas HTTP como JSON. Si una regla estaba mal, se reprocesa desde
  bronze sin volver a pedir nada al origen, y cada dato se puede rastrear hasta su origen.
- La carga usa `PUT` a un stage y `COPY INTO`, no inserciones fila a fila. `OPS.LOAD_LOG` evita cargar dos veces
  un fichero y `OPS.KAFKA_OFFSETS` guarda hasta dónde se ha leído cada partición: `backfill` y `run-day` se
  pueden repetir sin duplicar nada.
- **Silver** aplica las reglas con SQL. `SALES_LINES` une los dos TPV con un `DQ_STATUS` por línea.
  `STORE_VERSIONS` y `PRODUCT_VERSIONS` son historias SCD2 (técnica *gaps and islands*) para saber la región o
  la familia vigentes en el momento de la venta. `FX_RATES_DAILY` rellena fines de semana y festivos.
- **Gold** es un modelo en estrella (`FACT_SALES_LINE` con `DIM_DATE`, `DIM_STORE` y `DIM_PRODUCT`) más la vista
  del contrato y agregados precalculados para la API (`AGG_STORE_DAILY`, `AGG_MODEL_COUNTRY_DAILY`, `DIM_MODEL`).
- `run-day` empieza en el día siguiente al *watermark* (`OPS.WATERMARKS`), así que también recupera días que se
  hubieran saltado.

### Calidad de datos

Al final de cada carga se ejecutan cuatro checks y se guardan en `OPS.DQ_RESULTS`:

| Check | Qué comprueba |
|---|---|
| `reconciliacion_cierre_caja` | Tienda-días cuyo gold no cuadra con los totales de control del origen |
| `lineas_repetidas` | Claves `TICKET_ID` + `LINE_NO` repetidas en la vista |
| `datos_sin_rellenar` | Líneas sin región, familia, precio de tarifa o importe en euros |
| `productos_desconocidos` | Líneas de SKUs que el catálogo nunca publicó |

Un check que falla se registra y se avisa, pero no detiene la carga: es preferible tener los datos con el aviso
que no tener datos. La vista `OPS.V_CONTROL_RECONCILIATION` muestra la reconciliación tienda a tienda y día a día.

### API: agregados en memoria

La API no consulta Snowflake en cada petición. Al arrancar carga los agregados de gold en memoria (importes en
céntimos enteros, para que las sumas no acumulen errores de redondeo) y cada 30 segundos mira el *watermark*: si
hay una carga nueva, construye una foto nueva y la sustituye de golpe. Si el refresco falla, sigue sirviendo la
foto anterior.

- Por qué: el contrato pide p95 < 300 ms y datos nuevos en menos de 5 minutos. Una consulta a Snowflake por
  petición costaría por sí sola entre 200 ms y un segundo.
- Resultado: p95 de 11 ms con 8 usuarios a la vez (`tools/perf_api.py`) y de 65 ms con 150 usuarios en el test
  de carga k6 del kit.
- Errores en formato Problem Details (`application/problem+json`): 400 para fechas mal formadas, `from > to`,
  más de 92 días, país desconocido o `limit` fuera de 1–50, y 404 para una tienda que no existe.
- Extra: `GET /v1/stores`, la lista de tiendas que usa el dashboard.

### Procesamiento de eventos

`make stream` lee `pos-a.tickets` y publica en `sales.enriched` un mensaje por línea de venta o devolución, con
clave `TICKET_ID-LINE_NO`. No pasa por Snowflake: aplica en Python las mismas reglas que silver aplica en SQL, y
el resultado coincide campo a campo con la vista.

- **Datos de referencia:** el catálogo se reconstruye en memoria leyendo `catalog.products` desde el principio
  (historia completa de cada SKU); las fotos de tiendas y los tipos de cambio se piden a la API del origen y se
  guardan en caché, porque cambian como mucho una vez al día.
- **Versiones:** una versión nueva vuelve a publicar sus líneas; si anula una línea que existía, se publica un
  *tombstone* (valor vacío). Reenvíos y versiones antiguas que llegan tarde se ignoran.
- **Producto aún desconocido:** la línea se publica igualmente con `enrichment_status = PRODUCT_PENDING`, para
  no romper la latencia, y se republica completa cuando llega el producto. Un cambio de catálogo con fecha
  anterior a ventas ya publicadas también las republica corregidas.
- **Garantías:** *at-least-once*. El offset de `pos-a.tickets` se confirma solo después de que Kafka confirme lo
  publicado; un reinicio puede repetir mensajes, pero como vale el último por clave, el resultado no cambia. Al
  arrancar vuelve a leer, sin publicar, los tickets ya procesados para reconstruir su estado.
- **Latencia:** cada mensaje se publica en cuanto se procesa (lectura cada 0,2 s, envío cada 20 ms, confirmación
  cada 0,5 s). Las estadísticas del log incluyen la latencia máxima, calculada con la marca de tiempo de Kafka.
- Campos extra (el contrato los permite): `country_code`, `model_code`, `fx_units_per_eur`, `ticket_version`,
  `enrichment_status` y `processed_at`.

### Dashboard

React + Vite, servido por nginx en un Dockerfile de dos etapas (Node construye; nginx solo sirve `dist`). nginx
hace de proxy de `/v1` hacia la API, así que el navegador solo habla con `:8080` y no hay problemas de CORS.

- No tiene fechas fijas: el rango por defecto son los últimos 30 días hasta la fecha de `/v1/meta/freshness`.
- La vista de país va en euros para poder comparar países; el detalle de tienda, en moneda local y en euros.
  Cada etiqueta indica su moneda.
- Secciones: filtros, KPIs, ventas por día, top de modelos (10, 20 o 50) y detalle de tienda con región actual y
  tasa de devolución.

### Servidor MCP

Cada herramienta (`get_daily_kpis`, `get_store_kpis`, `get_top_products`, `get_freshness` y el extra
`list_stores`) llama a su endpoint de la API y devuelve exactamente su JSON. Las reglas viven en un solo sitio, la
API; el dashboard y el MCP son dos formas de consumirla. Un error de la API llega al asistente como error de la
herramienta, con el Problem Details dentro.

### Tests

`make test` ejecuta 51 tests en menos de un segundo, sin Snowflake, Kafka ni el origen: usan datos inventados y
dobles de prueba (*fakes*).

- Stream: lectura de las tres versiones de esquema, mensajes corruptos o inválidos, día de negocio local, conversión a euros,
  historia del catálogo fuera de orden, caché de tiendas y tipos de cambio, versiones, *tombstones*, producto
  pendiente y región vigente el día de la venta.
- API: los errores 400 y 404 del contrato, los días sin actividad con `has_data: false`, el límite de 92 días por
  dentro y por fuera, el desempate del top por `model_code` y `returns_rate` nulo sin ventas.

## Qué he dejado fuera y qué haría con más tiempo

- **Estado del stream en memoria.** Es suficiente para este volumen y se reconstruye al arrancar (unos 15 s
  sobre el histórico). Con mucho más volumen lo llevaría a un *state store* (Kafka Streams, Flink o RocksDB) y
  particionaría el procesamiento por clave para escalar en horizontal.
- **Republicaciones con el mismo contenido.** Una reexportación idéntica con fecha más reciente vuelve a
  publicar las mismas líneas. No cambia el resultado (vale el último por clave), pero se podría evitar comparando
  un hash del contenido.
- **Mensajes rechazados del stream.** Ahora se cuentan en el log por motivo; los guardaría en un topic de
  descartes (DLQ) para poder revisarlos.
- **Transformaciones incrementales.** Silver y gold se recalculan con SQL en cada carga, que a este volumen tarda
  poco. Con más datos las haría incrementales por fecha (`MERGE`) o con dbt, que además aporta tests de datos y
  documentación del linaje.
- **Alertas.** Los checks de calidad se registran en `OPS.DQ_RESULTS`, pero no avisan a nadie; los conectaría a
  una alerta.
- **Integración continua.** Un workflow que ejecute `make test` en cada push.
- **MCP.** Uso la versión 1 del SDK (`mcp`), fijada, porque la 2 acaba de salir con cambios en la API. Migrarlo
  es un cambio acotado.
- **Avisos de dependencias.** El `TestClient` de FastAPI avisa de que `httpx` quedará obsoleto en sus tests.
- **Dashboard.** No tiene autenticación ni tests propios de interfaz.
- **Entorno de Snowflake.** La cuenta de pruebas que he usado está en AWS; el código no depende del proveedor
  de nube.

## Uso de IA

He usado un asistente de IA como apoyo durante el desarrollo. He revisado y probado todo el código, y puedo
explicar cada decisión.
