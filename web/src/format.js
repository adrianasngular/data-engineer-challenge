const eur = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" });
const int = new Intl.NumberFormat("es-ES", { useGrouping: "always" });

export const formatEur = (value) => eur.format(value);
export const formatInt = (value) => int.format(value);

// Suma (o resta) días a una fecha "YYYY-MM-DD"
export function addDays(isoDate, days) {
  const d = new Date(isoDate + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}