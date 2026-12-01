import { useChartTheme } from "../components/charts/useChartTheme";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useState } from "react";
import { post, useApi } from "../api";
import { Badge, Card, Empty, ErrorBox, NotConnected, PageHeader } from "../components/ui";

interface Group { key: string; videos: number; avg_views: number; avg_pct_viewed: number }
interface A {
  connected: boolean;
  has_data: boolean;
  timeseries: { date: string; views: number; subscribers: number; likes: number; comments: number; shares: number }[];
  top_videos: { video_id: number; title: string; views: number; avg_pct_viewed: number | null; snapshot: string;
    retention_curve: [number, number][]; traffic_sources: Record<string, number> }[];
  by_topic: Group[];
  by_style: Group[];
  by_voice: Group[];
}
interface VariantStat { n: number; mean: number | null; sd: number | null }
interface Exp {
  id: number; name: string; hypothesis: string; variable: string; variants: string[]; status: string;
  min_sample_size: number; conclusion: string | null; assignable: boolean;
  result: { variants?: Record<string, VariantStat>; ready?: boolean; winner?: string | null; gap?: number; se?: number; applied?: boolean };
}
interface Exps { experiments: Exp[]; min_samples: number; auto_apply: boolean; category_bonus: Record<string, number> }


export default function Analytics() {
  const t = useChartTheme(); const [C0, C1, C2] = [t.colors[0], t.colors[1], t.colors[4]];
  const a = useApi<A>("/analytics", 60000);
  const ex = useApi<Exps>("/experiments", 60000);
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
                <defs><linearGradient id="v" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={C0} stopOpacity={0.5} /><stop offset="1" stopColor={C0} stopOpacity={0} /></linearGradient></defs>
                <CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey="date" {...t.axis} /><YAxis {...t.axis} /><Tooltip {...t.tooltip} />
                <Area dataKey="views" stroke={C0} fill="url(#v)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Subscribers gained">
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={a.data.timeseries}><CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey="date" {...t.axis} /><YAxis {...t.axis} /><Tooltip {...t.tooltip} /><Line dataKey="subscribers" stroke={C1} strokeWidth={2} dot={false} /></LineChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Engagement">
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={a.data.timeseries}><CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey="date" {...t.axis} /><YAxis {...t.axis} /><Tooltip {...t.tooltip} />
                <Bar dataKey="likes" stackId="e" fill={C0} /><Bar dataKey="comments" stackId="e" fill={C1} /><Bar dataKey="shares" stackId="e" fill={C2} /></BarChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Best-performing videos">
            <ul className="space-y-2 text-sm">{a.data.top_videos.map((v) => <li key={v.video_id} className="flex justify-between gap-2"><span className="truncate text-zinc-200">{v.title}</span><span className="tabular-nums text-zinc-400">{v.views.toLocaleString()} · {v.avg_pct_viewed?.toFixed(0) ?? "—"}%</span></li>)}</ul>
          </Card>
          <GroupChart title="Topic performance (avg % viewed)" data={a.data.by_topic} />
          <GroupChart title="Animation style performance (avg % viewed)" data={a.data.by_style} />
          <GroupChart title="Narrator voice performance (avg % viewed)" data={a.data.by_voice} />
          <Retention videos={a.data.top_videos} />
        </div>
      )}
      <h2 className="mb-3 mt-10 text-sm font-semibold text-zinc-200">Experiments</h2>
      {ex.error && <ErrorBox error={ex.error} />}
      {ex.data && <Experiments data={ex.data} reload={ex.reload} />}
    </>
  );
}

function GroupChart({ title, data }: { title: string; data: Group[] }) {
  const t = useChartTheme(); const [C0] = [t.colors[0]];
  return (
    <Card title={title}>
      <ResponsiveContainer width="100%" height={220}>
        <BarChart data={data} layout="vertical"><CartesianGrid stroke={t.grid} horizontal={false} /><XAxis type="number" {...t.axis} /><YAxis type="category" dataKey="key" width={120} {...t.axis} /><Tooltip {...t.tooltip} /><Bar dataKey="avg_pct_viewed" fill={C0} radius={[0, 4, 4, 0]} /></BarChart>
      </ResponsiveContainer>
    </Card>
  );
}

function Retention({ videos }: { videos: A["top_videos"] }) {
  const t = useChartTheme(); const [C2] = [t.colors[4]];
  const withCurve = videos.filter((v) => v.retention_curve.length);
  const [id, setId] = useState<number | null>(null);
  const v = withCurve.find((x) => x.video_id === id) ?? withCurve[0];
  return (
    <Card title="Audience retention (7-day)" right={withCurve.length > 1 && (
      <select className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-1 text-xs" value={v?.video_id} onChange={(e) => setId(Number(e.target.value))}>
        {withCurve.map((x) => <option key={x.video_id} value={x.video_id}>{x.title}</option>)}
      </select>)}>
      {!v ? <Empty title="No retention curve yet">Curves arrive with each video's 7-day snapshot, about 9 days after it goes live.</Empty> : (
        <>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={v.retention_curve.map(([t, r]) => ({ t: Math.round(t * 100), r: Math.round(r * 100) }))}>
              <CartesianGrid stroke={t.grid} vertical={false} /><XAxis dataKey="t" unit="%" {...t.axis} /><YAxis unit="%" {...t.axis} /><Tooltip {...t.tooltip} />
              <Line dataKey="r" name="still watching" stroke={C2} strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
          <div className="mt-2 flex flex-wrap gap-2 text-xs text-zinc-400">
            {Object.entries(v.traffic_sources).sort((x, y) => y[1] - x[1]).map(([k, n]) => <span key={k}>{k.replace(/_/g, " ").toLowerCase()}: {n.toLocaleString()}</span>)}
          </div>
        </>
      )}
    </Card>
  );
}

function Experiments({ data, reload }: { data: Exps; reload: () => void }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const apply = async (e: Exp) => {
    setBusy(e.id); setErr(null);
    try { await post(`/experiments/${e.id}/apply`); reload(); } catch (x) { setErr(x instanceof Error ? x.message : String(x)); } finally { setBusy(null); }
  };
  const bonus = Object.entries(data.category_bonus);
  return (
    <div className="space-y-4">
      {err && <ErrorBox error={err} />}
      {!data.experiments.length && (
        <Card><Empty title="No experiments yet">The Continuous Improvement agent starts style, voice and hook-length experiments the first time it runs after videos are published. Each variant needs {data.min_samples} videos before anything is concluded.</Empty></Card>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        {data.experiments.map((e) => {
          const stats = e.result.variants ?? {};
          const need = Math.max(data.min_samples, e.min_sample_size);
          return (
            <Card key={e.id} title={e.name} right={<Badge tone={e.status === "concluded" ? "green" : "blue"}>{e.status}</Badge>}>
              <p className="mb-3 text-xs text-zinc-400">{e.hypothesis}</p>
              <ul className="space-y-1.5 text-sm">
                {e.variants.map((v) => {
                  const s = stats[v];
                  return (
                    <li key={v} className="flex items-center justify-between gap-2">
                      <span className={`truncate ${e.result.winner === v ? "font-medium text-emerald-300" : "text-zinc-300"}`}>{v.replace(/_/g, " ")}</span>
                      <span className="tabular-nums text-xs text-zinc-400">{s?.mean != null ? `${s.mean}% viewed` : "no data"} · {s?.n ?? 0}/{need} videos</span>
                    </li>
                  );
                })}
              </ul>
              {e.conclusion && <p className="mt-3 text-xs text-zinc-300">{e.conclusion}</p>}
              {e.status === "running" && e.result.ready && !e.result.winner && (
                <p className="mt-3 text-xs text-zinc-500">Enough videos, but no variant is clearly ahead yet{e.result.gap != null ? ` (gap ${e.result.gap} ± ${e.result.se})` : ""}. Still collecting.</p>
              )}
              {e.status === "concluded" && e.assignable && (
                e.result.applied ? <p className="mt-3 text-xs text-emerald-300">Applied as the default.</p> : (
                  <button className="mt-3 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-fg hover:bg-accent disabled:opacity-50"
                    disabled={busy === e.id} onClick={() => apply(e)}>{busy === e.id ? "Applying…" : `Make ${e.result.winner?.replace(/_/g, " ")} the default`}</button>)
              )}
              {e.status === "concluded" && !e.assignable && <p className="mt-3 text-xs text-zinc-500">Observed only: use this when writing or editing scripts.</p>}
            </Card>
          );
        })}
      </div>
      {bonus.length > 0 && (
        <Card title="Learned topic adjustments">
          <p className="mb-2 text-xs text-zinc-400">Added to the Strategist's idea score (between −5 and +5) from past retention by category.</p>
          <div className="flex flex-wrap gap-2">{bonus.map(([k, b]) => <Badge key={k} tone={b > 0 ? "green" : b < 0 ? "red" : "zinc"}>{`${k} ${b > 0 ? "+" : ""}${b}`}</Badge>)}</div>
        </Card>
      )}
      <p className="text-xs text-zinc-500">Winners are {data.auto_apply ? "applied automatically" : "applied only when you press the button"} (Settings › Learning).</p>
    </div>
  );
}
