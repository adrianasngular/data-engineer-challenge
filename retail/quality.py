"""Comprobaciones de calidad que se ejecutan al final de cada carga.

Cada comprobación es una consulta que cuenta las filas que incumplen una regla: 0 significa que todo está bien.
Los resultados se guardan en OPS.DQ_RESULTS. No detienen la carga: avisan.
"""

CHECKS = [
    ("reconciliacion_cierre_caja",
     "SELECT COUNT(*) FROM OPS.V_CONTROL_RECONCILIATION WHERE NOT IS_MATCH",
     "Tienda-días cuyo gold no cuadra con el cierre de caja"),
    ("lineas_repetidas",
     "SELECT COUNT(*) FROM (SELECT TICKET_ID, LINE_NO FROM GOLD.V_SALES_LINES GROUP BY 1, 2 HAVING COUNT(*) > 1)",
     "Claves TICKET_ID + LINE_NO repetidas en la vista"),
    ("datos_sin_rellenar",
     "SELECT COUNT(*) FROM GOLD.V_SALES_LINES WHERE REGION IS NULL OR FAMILY IS NULL "
     "OR LIST_PRICE_EUR IS NULL OR NET_AMOUNT_EUR IS NULL",
     "Líneas sin región, familia, precio de tarifa o importe en euros"),
    ("productos_desconocidos",
     "SELECT COUNT(*) FROM GOLD.FACT_SALES_LINE WHERE PRODUCT_SK = -1",
     "Líneas de SKUs que el catálogo nunca publicó"),
]


def run_checks(conn):
    print("Calidad de datos:")
    for name, sql, detail in CHECKS:
        cur = conn.cursor()
        cur.execute(sql)
        observed = cur.fetchone()[0]
        passed = observed == 0
        conn.cursor().execute(
            "INSERT INTO OPS.DQ_RESULTS (CHECK_NAME, PASSED, OBSERVED, DETAIL) VALUES (%s, %s, %s, %s)",
            (name, passed, observed, detail),
        )
        print(f"  {'OK   ' if passed else 'FALLO'} {name}: {observed}  ({detail})")