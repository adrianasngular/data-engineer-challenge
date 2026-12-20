import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatEur, formatInt } from "../format.js";

const WEEKDAYS = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];

const toDate = (iso) => new Date(iso + "T00:00:00Z");

// Etiqueta del eje X: "13/10"
function shortDay(iso) {
  const d = toDate(iso);
  return `${d.getUTCDate()}/${d.getUTCMonth() + 1}`;
}

// Recuadro que aparece al pasar el ratón por una barra
function ChartTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const day = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-date">
        {WEEKDAYS[toDate(day.date).getUTCDay()]} {shortDay(day.date)}
      </div>
      {day.has_data ? (
        <>
          <div>{formatEur(day.sales_net_eur)}</div>
          <div>{formatInt(day.tickets)} tickets</div>
        </>
      ) : (
        <div>Sin actividad</div>
      )}
    </div>
  );
}

export default function DailyChart({ days, title = "Ventas netas por día" }) {
  return (
    <section className="section">
      <h2 className="section-title">{title}</h2>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={days} margin={{ top: 8, right: 0, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="#eeeeee" />
          <XAxis
            dataKey="date"
            tickFormatter={shortDay}
            tick={{ fontSize: 10, fill: "#6b6b6b" }}
            axisLine={{ stroke: "#000" }}
            tickLine={false}
            minTickGap={12}
          />
          <YAxis
            tickFormatter={(v) => `${(v / 1000).toLocaleString("es-ES", { maximumFractionDigits: 1 })}k`}
            tick={{ fontSize: 10, fill: "#6b6b6b" }}
            axisLine={false}
            tickLine={false}
            width={40}
          />
          <Tooltip content={<ChartTooltip />} cursor={{ fill: "#f5f5f5" }} />
          <Bar dataKey="sales_net_eur" fill="#000" maxBarSize={18} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </section>
  );
}