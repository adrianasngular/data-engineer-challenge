import { useEffect, useState } from "react";
import { apiGet } from "./api.js";
import { addDays } from "./format.js";
import Filters from "./components/Filters.jsx";
import KpiCards from "./components/KpiCards.jsx";
import DailyChart from "./components/DailyChart.jsx";

export default function App() {
  const [freshness, setFreshness] = useState(null);
  const [filters, setFilters] = useState(null);
  const [daily, setDaily] = useState(null);
  const [error, setError] = useState(null);

  // 1) Al arrancar: hasta qué día hay datos, y filtros por defecto (los últimos 30 días)
  useEffect(() => {
    apiGet("/v1/meta/freshness")
      .then((f) => {
        setFreshness(f);
        setFilters({
          country: "ES",
          from: addDays(f.last_business_date, -29),
          to: f.last_business_date,
        });
      })
      .catch((e) => setError(e.message));
  }, []);

  // 2) Cada vez que cambian los filtros: pedir los KPIs diarios
  useEffect(() => {
    if (!filters) return;
    setError(null);
    apiGet("/v1/kpis/daily", filters)
      .then(setDaily)
      .catch((e) => {
        setDaily(null);
        setError(e.message);
      });
  }, [filters]);

  const updateFilters = (change) => setFilters((prev) => ({ ...prev, ...change }));

  return (
    <main className="page">
      <header className="header">
        <h1>Retail KPIs</h1>
        {freshness && (
          <span className="freshness">Datos hasta el {freshness.last_business_date}</span>
        )}
      </header>

      {filters && <Filters {...filters} onChange={updateFilters} />}
      {error && <p className="error">{error}</p>}
      {!daily && !error && <p>Cargando…</p>}
      {daily && <KpiCards totals={daily.totals} />}
      {daily && <DailyChart days={daily.days} />}
    </main>
  );
}