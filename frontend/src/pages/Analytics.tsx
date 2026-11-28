import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "../api";
import { Card, Empty, ErrorBox, NotConnected, PageHeader } from "../components/ui";

interface Group { key: string; videos: number; avg_views: number; avg_pct_viewed: number }
interface A {
  connected: boolean;
  has_data: boolean;
  timeseries: { date: string; views: number; subscribers: number; likes: number; comments: number; shares: number }[];
  top_videos: { video_id: number; title: string; views: number; avg_pct_viewed: number | null }[];
  by_topic: Group[];
  by_style: Group[];
}

const axis = { stroke: "#52525b", fontSize: 11, tickLine: false, axisLine: false };
const tooltip = { contentStyle: { background: "#121219", border: "1px solid #33333f", borderRadius: 8, fontSize: 12 } };

export default function Analytics() {
  const a = useApi<A>("/analytics", 60000);
  return (
    <>
      <PageHeader title="Analytics" subtitle="Private YouTube Analytics for your channel. Public view counts are never used as a substitute." />
      {a.error && <ErrorBox error={a.error} />}
      {a.data && !a.data.connected && (
        <div className="mb-6">
          <NotConnected what="YouTube Analytics API" phase={6}>Connect your channel with OAuth (Phase 4) and the Analytics agent will collect 24h, 48h and 7-day snapshots for every video.</NotConnected>
        </div>
      )}
      {a.data && !a.data.has_data ? (
        <Card><Empty title="No analytics data yet">Charts for views, subscribers, engagement, retention, best videos, topic and animation-style performance appear here once data is collected.</Empty></Card>
      ) : a.data && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Views over time">
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={a.data.timeseries}>
                <defs><linearGradient id="v" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8b5cf6" stopOpacity={0.5} /><stop offset="1" stopColor="#8b5cf6" stopOpacity={0} /></linearGradient></defs>
                <CartesianGrid stroke="#24242f" vertical={false} /><XAxis dataKey="date" {...axis} /><YAxis {...axis} /><Tooltip {...tooltip} />
                <Area dataKey="views" stroke="#8b5cf6" fill="url(#v)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Subscribers gained">
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={a.data.timeseries}><CartesianGrid stroke="#24242f" vertical={false} /><XAxis dataKey="date" {...axis} /><YAxis {...axis} /><Tooltip {...tooltip} /><Line dataKey="subscribers" stroke="#3b82f6" strokeWidth={2} dot={false} /></LineChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Engagement">
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={a.data.timeseries}><CartesianGrid stroke="#24242f" vertical={false} /><XAxis dataKey="date" {...axis} /><YAxis {...axis} /><Tooltip {...tooltip} />
                <Bar dataKey="likes" stackId="e" fill="#8b5cf6" /><Bar dataKey="comments" stackId="e" fill="#3b82f6" /><Bar dataKey="shares" stackId="e" fill="#22d3ee" /></BarChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Best-performing videos">
            <ul className="space-y-2 text-sm">{a.data.top_videos.map((v) => <li key={v.video_id} className="flex justify-between gap-2"><span className="truncate text-zinc-200">{v.title}</span><span className="tabular-nums text-zinc-400">{v.views.toLocaleString()} · {v.avg_pct_viewed?.toFixed(0) ?? "—"}%</span></li>)}</ul>
          </Card>
          <GroupChart title="Topic performance (avg % viewed)" data={a.data.by_topic} />
          <GroupChart title="Animation style performance (avg % viewed)" data={a.data.by_style} />
        </div>
      )}
    </>
  );
}

function GroupChart({ title, data }: { title: string; data: Group[] }) {
  return (
    <Card title={title}>
      <ResponsiveContainer width="100%" height={220}>
        <BarChart data={data} layout="vertical"><CartesianGrid stroke="#24242f" horizontal={false} /><XAxis type="number" {...axis} /><YAxis type="category" dataKey="key" width={120} {...axis} /><Tooltip {...tooltip} /><Bar dataKey="avg_pct_viewed" fill="#8b5cf6" radius={[0, 4, 4, 0]} /></BarChart>
      </ResponsiveContainer>
    </Card>
  );
}
