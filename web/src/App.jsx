import { useEffect, useState } from "react";

export default function App() {
  const [freshness, setFreshness] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch("/v1/meta/freshness")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(setFreshness)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <main>
      <h1>Retail KPIs</h1>
      {error && <p>Error: {error}</p>}
      {!freshness && !error && <p>Cargando…</p>}
      {freshness && (
        <p>Datos hasta el <strong>{freshness.last_business_date}</strong></p>
      )}
    </main>
  );
}