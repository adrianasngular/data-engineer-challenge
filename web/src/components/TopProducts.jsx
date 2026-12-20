import { formatEur, formatInt } from "../format.js";

const LIMITS = [10, 20, 50];

export default function TopProducts({ data, limit, onLimitChange }) {
  // La barra de cada fila es proporcional a las ventas del número 1
  const maxSales = data.items.length > 0 ? data.items[0].sales_net_eur : 0;

  return (
    <section className="section">
      <div className="section-header">
        <h2 className="section-title">Modelos más vendidos</h2>
        <div className="segmented">
          {LIMITS.map((n) => (
            <button
              key={n}
              className={n === limit ? "active" : ""}
              onClick={() => onLimitChange(n)}
            >
              Top {n}
            </button>
          ))}
        </div>
      </div>

      {data.items.length === 0 ? (
        <p className="empty">Sin ventas en este periodo</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th className="num">#</th>
              <th>Modelo</th>
              <th>Familia</th>
              <th className="num">Unidades</th>
              <th className="num">Ventas netas (EUR)</th>
              <th className="bar-col"></th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((item) => (
              <tr key={item.model_code}>
                <td className="num muted">{item.rank}</td>
                <td>
                  <div>{item.model_name}</div>
                  <div className="code">{item.model_code}</div>
                </td>
                <td className="muted">{item.family}</td>
                <td className="num">{formatInt(item.units)}</td>
                <td className="num">{formatEur(item.sales_net_eur)}</td>
                <td className="bar-col">
                  <div
                    className="share-bar"
                    style={{ width: `${maxSales ? (item.sales_net_eur / maxSales) * 100 : 0}%` }}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}