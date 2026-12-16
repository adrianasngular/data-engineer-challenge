# Hallazgos de la exploración

## Tiendas (API, /v1/stores/snapshot)
- La foto de tiendas cambia con el tiempo:
  - 16-oct: apertura de ES-ZAZ-001 (pasa de 39 a 40 tiendas).
  - 19-oct: ES-BCN-001, ES-PMI-001 y ES-VLC-002 pasan a la región IBERIA-ESTE.
  - 28-oct: FR-LIL-001 pasa de STANDARD a FLAGSHIP.
- **Regla:** guardar el historial de tiendas (SCD2) y usar la región del día de negocio de cada venta.
- Hay 5 zonas horarias: el día de negocio debe calcularse con la zona de la tienda.
- GB y PT usan el TPV antiguo (CSV por la API); ES, FR y MX el nuevo (Kafka). Monedas: EUR, GBP y MXN.

## Tickets del TPV nuevo (Kafka, pos-a.tickets)
- 164.457 mensajes, 3 versiones de esquema (cabecera schema-version).
- 11 mensajes venenosos: JSON cortado, "PING", HTML de error, bytes basura.
  **Regla:** no romper; apartarlos y seguir.
- 3 HEARTBEAT (campo `type`): no son ventas. **Regla:** ignorarlos.
- Tickets sin `channel` (antes del 7-oct). **Regla:** si falta, STORE.
- Las devoluciones traen `original_ticket_id`.
- 2.732 tickets llegan más de una vez (¿reenvíos o versiones corregidas?).
- Tienda XX-TST-999: de pruebas, no está en el maestro. **Regla:** excluirla.
- `ts` está en UTC; `exported_at` es cuándo se envió (no cuándo se vendió).

### Detalle de los tickets
- De los 2.732 tickets repetidos: 2.310 son reenvíos idénticos y 422 son correcciones (version 2, cambia el descuento).
- Una versión antigua puede llegar DESPUÉS de la corrección. **Regla:** gana la versión más alta, no la última en llegar.
- Versión 3 del esquema: importes como texto ("43.46"); a veces aún como número. **Regla:** convertir siempre a número.
- Devoluciones: qty e importes negativos. **Regla:** LINE_TYPE=RETURN y valores en positivo.
- 1.279 líneas con qty=0 (anuladas). **Regla:** excluirlas; un ticket sin líneas válidas no cuenta como ticket.
- Canal ONLINE (click & collect): se asigna a la tienda de recogida y se fecha en su día local.

## Ventas del TPV antiguo (CSV por la API, /v1/exports)
- 42 ficheros (uno por día), separados por ";", comprimidos en .gz. La API da nº de filas y sha256 para validar.
- ticket_id con ceros a la izquierda. **Regla:** tratarlo siempre como texto.
- local_datetime en hora LOCAL de la tienda. **Regla:** día de negocio = su fecha.
- Decimales: coma en PT ("78,95"), punto en GB ("60.99"). **Regla:** aceptar ambos.
- loyalty_email: dato personal, no necesario. **Regla:** no guardarlo en claro.
- 2.361 líneas repetidas entre ficheros. **Regla:** una por ticket_id + line_no, la del fichero más reciente.
- 5.282 filas llegan en un fichero posterior a su día. **Regla:** el día sale de local_datetime, no del fichero.
- Desde el 12-oct, gross_amount y net_amount vienen INTERCAMBIADOS (neto > bruto).
  **Regla:** fila a fila, si neto > bruto, intercambiarlos.

## Catálogo (Kafka, catalog.products) — CDC
- 21.021 eventos: 18.308 altas (I), 2.672 modificaciones (U), 41 bajas (D); 17.914 SKUs.
- Las bajas (D) llegan con after = None. **Regla:** conservar los últimos atributos conocidos.
- 449 eventos reenviados (mismo seq). **Regla:** cada seq una sola vez.
- 30 SKUs con cambios desordenados. **Regla:** ordenar por changed_at, no por llegada.
- Cambian el precio (rebajas, 19-oct) y la familia (reorganización, 24-oct); bajas el 05-nov.
- **Regla:** historial de producto (SCD2); familia y precio de tarifa vigentes en el instante de la venta.
- La API (top productos) usa la familia ACTUAL del modelo; la vista, la histórica.

## Tipos de cambio (API, /v1/fx-rates)
- Base EUR: unidades de moneda por 1 euro (1 € = 19,8967 MXN). **Para pasar a euros se divide.**
- Valores como texto. **Regla:** convertir a número decimal.
- No se publican en fines de semana ni festivos (p. ej. viernes 23-oct).
  **Regla:** usar el último tipo publicado en o antes del día de negocio.

## Totales de control (API, /v1/control-totals)
- Resumen por tienda y día de un sistema independiente: tickets, unidades e importes netos
  de ventas y devoluciones, en moneda local.
- No se cargan en el modelo como ventas: sirven para RECONCILIAR (comprobar que el pipeline cuadra).
