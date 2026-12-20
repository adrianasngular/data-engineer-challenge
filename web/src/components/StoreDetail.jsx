import { formatAmount, formatInt, formatPercent } from "../format.js";
import DailyChart from "./DailyChart.jsx";

export default function StoreDetail({ stores, storeCode, onStoreChange, data }) {
  const totals = data?.totals;

  const cards = totals
    ? [
        { label: `Ventas netas (${data.currency})`, value: formatAmount(totals.sales_net_local) },
        // Si la tienda no es de la zona euro, mostramos también el importe en euros
        ...(data.currency !== "EUR"
          ? [{ label: "Ventas netas (EUR)", value: formatAmount(totals.sales_net_eur) }]
          : []),
        { label: "Tickets", value: formatInt(totals.tickets) },
        { label: "Unidades vendidas", value: formatInt(totals.sales_units) },
        { label: "Unidades devueltas", value: formatInt(totals.returns_units) },
        {
          label: "Tasa de devolución",
          value: totals.returns_rate === null ? "—" : formatPercent(totals.returns_rate),
        },
      ]
    : [];

  return (
    <section className="section">
      <div className="section-header">
        <h2 className="section-title">Detalle de tienda</h2>
        <div className="filters inline">
          <label>
            Tienda
            <select value={storeCode ?? ""} onChange={(e) => onStoreChange(e.target.value)}>
              {stores.map((code) => (
                <option key={code} value={code}>{code}</option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {data && (
        <>
          <p className="store-meta">
            Región <strong>{data.region}</strong> · Moneda <strong>{data.currency}</strong>
          </p>
          <div className="cards compact">
            {cards.map((card) => (
              <div key={card.label} className="card">
                <span className="card-label">{card.label}</span>
                <strong className="card-value">{card.value}</strong>
              </div>
            ))}
          </div>
          <DailyChart days={data.days} title="Ventas netas por día (EUR)" />
        </>
      )}
    </section>
  );
}