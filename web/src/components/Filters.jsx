// Los países que admite la API (vienen del contrato serving-api.yaml)
const COUNTRIES = [
  { code: "ES", name: "España" },
  { code: "FR", name: "Francia" },
  { code: "GB", name: "Reino Unido" },
  { code: "MX", name: "México" },
  { code: "PT", name: "Portugal" },
];

export default function Filters({ country, from, to, onChange }) {
  return (
    <div className="filters">
      <label>
        País
        <select value={country} onChange={(e) => onChange({ country: e.target.value })}>
          {COUNTRIES.map((c) => (
            <option key={c.code} value={c.code}>{c.name}</option>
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