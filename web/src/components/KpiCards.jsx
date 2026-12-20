import { formatEur, formatInt } from "../format.js";

export default function KpiCards({ totals }) {
  const averageTicket = totals.tickets > 0 ? totals.sales_net_eur / totals.tickets : null;

  const cards = [
    { label: "Ventas netas (EUR)", value: formatEur(totals.sales_net_eur) },
    { label: "Tickets", value: formatInt(totals.tickets) },
    { label: "Ticket medio (EUR)", value: averageTicket === null ? "—" : formatEur(averageTicket) },
    { label: "Unidades vendidas", value: formatInt(totals.sales_units) },
    { label: "Devoluciones (EUR)", value: formatEur(totals.returns_net_eur) },
  ];

  return (
    <div className="cards">
      {cards.map((card) => (
        <div key={card.label} className="card">
          <span className="card-label">{card.label}</span>
          <strong className="card-value">{card.value}</strong>
        </div>
      ))}
    </div>
  );
}