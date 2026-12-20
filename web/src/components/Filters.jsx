// Los países que admite la API (vienen del contrato serving-api.yaml)
const COUNTRIES = ["ES", "FR", "GB", "MX", "PT"];

export default function Filters({ country, from, to, onChange }) {
  return (
    <div className="filters">
      <label>
        País
        <select value={country} onChange={(e) => onChange({ country: e.target.value })}>
          {COUNTRIES.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
      </label>
      <label>
        Desde
        <input type="date" value={from} onChange={(e) => onChange({ from: e.target.value })} />
      </label>
      <label>
        Hasta
        <input type="date" value={to} onChange={(e) => onChange({ to: e.target.value })} />
      </label>
    </div>
  );
}