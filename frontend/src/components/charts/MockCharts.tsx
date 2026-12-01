import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useChartTheme } from "./useChartTheme";

type Row = Record<string, string | number>;

export function AreaSeries({ data, x, y, height = 260 }: { data: Row[]; x: string; y: string; height?: number }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ left: -16, right: 4, top: 8 }}>
        <defs><linearGradient id="areaG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={t.colors[0]} stopOpacity={0.3} /><stop offset="1" stopColor={t.colors[0]} stopOpacity={0} /></linearGradient></defs>
        <CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey={x} {...t.axis} /><YAxis {...t.axis} /><Tooltip {...t.tooltip} />
        <Area dataKey={y} stroke={t.colors[0]} strokeWidth={2} fill="url(#areaG)" />
      </AreaChart>
    </ResponsiveContainer>
  );
}
export function LineSeries({ data, x, keys, height = 260 }: { data: Row[]; x: string; keys: string[]; height?: number }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ left: -16, right: 4, top: 8 }}>
        <CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey={x} {...t.axis} /><YAxis {...t.axis} /><Tooltip {...t.tooltip} />
        {keys.map((k, i) => <Line key={k} dataKey={k} stroke={t.colors[i]} strokeWidth={2} dot={false} />)}
      </LineChart>
    </ResponsiveContainer>
  );
}
export function BarSeries({ data, x, keys, height = 260 }: { data: Row[]; x: string; keys: string[]; height?: number }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: -16, right: 4, top: 8 }}>
        <CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey={x} {...t.axis} /><YAxis {...t.axis} /><Tooltip {...t.tooltip} cursor={{ fill: t.grid, opacity: 0.5 }} />
        {keys.map((k, i) => <Bar key={k} dataKey={k} fill={t.colors[i]} radius={[5, 5, 0, 0]} maxBarSize={22} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}
export function Donut({ data, height = 220 }: { data: { name: string; value: number }[]; height?: number }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <PieChart>
        <Tooltip {...t.tooltip} />
        <Pie data={data} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="88%" paddingAngle={3} stroke="none" cornerRadius={4}>
          {data.map((_, i) => <Cell key={i} fill={t.colors[i % t.colors.length]} />)}
        </Pie>
      </PieChart>
    </ResponsiveContainer>
  );
}
