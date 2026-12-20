const eur = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" });
const int = new Intl.NumberFormat("es-ES", { useGrouping: "always" });
const pct = new Intl.NumberFormat("es-ES", { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 2 });
const dec = new Intl.NumberFormat("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always" });

export const formatEur = (value) => eur.format(value);
export const formatInt = (value) => int.format(value);
export const formatPercent = (value) => pct.format(value);

// Importe sin símbolo de moneda (cuando la moneda ya aparece en la etiqueta)
export const formatAmount = (value) => dec.format(value);

// Importe en la moneda que se indique (EUR, MXN, GBP...)
export function formatMoney(value, currency) {
  return new Intl.NumberFormat("es-ES", { style: "currency", currency, useGrouping: "always" }).format(value);
}

// Suma (o resta) días a una fecha "YYYY-MM-DD"
export function addDays(isoDate, days) {
  const d = new Date(isoDate + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}