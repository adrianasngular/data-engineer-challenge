import { useEffect, useState } from "react";
import { apiGet } from "./api.js";
import { addDays } from "./format.js";
import Filters from "./components/Filters.jsx";
import KpiCards from "./components/KpiCards.jsx";
import DailyChart from "./components/DailyChart.jsx";
import TopProducts from "./components/TopProducts.jsx";
import StoreDetail from "./components/StoreDetail.jsx";

export default function App() {
  const [freshness, setFreshness] = useState(null);
  const [filters, setFilters] = useState(null);
  const [daily, setDaily] = useState(null);
  const [top, setTop] = useState(null);
  const [topLimit, setTopLimit] = useState(10);
  const [stores, setStores] = useState([]);
  const [storeCode, setStoreCode] = useState(null);
  const [storeKpis, setStoreKpis] = useState(null);
  const [error, setError] = useState(null);

  // 1) Al arrancar: hasta qué día hay datos (filtros por defecto) y la lista de tiendas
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

    apiGet("/v1/stores")
      .then((data) => {
        const list = Array.isArray(data) ? data : data.stores;
        setStores(list.map((s) => s.store_code).sort());
      })
      .catch(() => setStores([]));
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

  // 3) Cada vez que cambian los filtros o el tamaño del top: pedir el top de modelos
  useEffect(() => {
    if (!filters) return;
    apiGet("/v1/products/top", { ...filters, limit: topLimit })
      .then(setTop)
      .catch(() => setTop(null)); // el mensaje de error ya lo muestra el bloque 2
  }, [filters, topLimit]);

  // Tiendas del país elegido; si la tienda seleccionada no es de ese país, cogemos la primera
  const countryStores = filters ? stores.filter((code) => code.startsWith(filters.country + "-")) : [];
  const activeStore = countryStores.includes(storeCode) ? storeCode : countryStores[0] ?? null;

  // 4) Cada vez que cambian la tienda o las fechas: pedir los KPIs de la tienda
  useEffect(() => {
    if (!filters || !activeStore) return;
    apiGet(`/v1/stores/${activeStore}/kpis`, { from: filters.from, to: filters.to })
      .then(setStoreKpis)
      .catch(() => setStoreKpis(null));
  }, [activeStore, filters]);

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
      {daily && <DailyChart days={daily.days} title="Ventas netas por día (EUR)" />}
      {top && <TopProducts data={top} limit={topLimit} onLimitChange={setTopLimit} />}
      {countryStores.length > 0 && (
        <StoreDetail
          stores={countryStores}
          storeCode={activeStore}
          onStoreChange={setStoreCode}
          data={storeKpis}
        />
      )}
    </main>
  );
}