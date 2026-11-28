import { useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Eye, Film, Play, Upload, UserPlus, Percent } from "lucide-react";
import { post, useApi, type Integration, type Run, type Topic } from "../api";
import { Badge, Card, Empty, ErrorBox, NotConnected, PageHeader, Stat, ago } from "../components/ui";
import { RunList } from "../components/RunList";

interface Summary {
  videos_generated: number;
  videos_published: number;
  awaiting_approval: number;
  ideas_proposed: number;
  analytics_connected: boolean;
  has_analytics: boolean;
  total_views: number | null;
  subscribers_gained: number | null;
  avg_pct_viewed: number | null;
  latest_topics: Topic[];
}

export default function Dashboard() {
  const summary = useApi<Summary>("/dashboard", 10000);
  const runs = useApi<Run[]>("/pipeline-runs?limit=8", 5000);
  const integrations = useApi<Integration[]>("/integrations");
  const [starting, setStarting] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const startDiscovery = async () => {
    setStarting(true);
    setMsg(null);
    try {
      const r = await post<Run>("/pipeline-runs", { kind: "discovery" });
      setMsg(`Discovery run #${r.id} queued.`);
      runs.reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setStarting(false);
    }
  };

  const s = summary.data;
  const ready = integrations.data?.filter((i) => i.status === "ready").length ?? 0;
  const total = integrations.data?.length ?? 0;
  const dash = (v: number | null | undefined, fmt = (n: number) => n.toLocaleString()) => (v === null || v === undefined ? "—" : fmt(v));

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle="What the production system is doing right now."
        actions={
          <button className="btn-primary" onClick={startDiscovery} disabled={starting}>
            <Play className="h-4 w-4" /> Run trend discovery
          </button>
        }
      />
      {msg && <div className="mb-4 rounded-lg border border-ink-600 bg-ink-850 px-4 py-2 text-sm text-zinc-300">{msg}</div>}
      {summary.error && <ErrorBox error={summary.error} />}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Generated" value={dash(s?.videos_generated)} icon={<Film className="h-4 w-4" />} />
        <Stat label="Published" value={dash(s?.videos_published)} icon={<Upload className="h-4 w-4" />} />
        <Stat label="Awaiting approval" value={dash(s?.awaiting_approval)} icon={<CheckCircle2 className="h-4 w-4" />} />
        <Stat label="Channel views" value={dash(s?.total_views)} hint={s && !s.has_analytics ? "No analytics yet" : undefined} icon={<Eye className="h-4 w-4" />} />
        <Stat label="Subscribers gained" value={dash(s?.subscribers_gained)} hint={s && !s.has_analytics ? "No analytics yet" : undefined} icon={<UserPlus className="h-4 w-4" />} />
        <Stat label="Avg % viewed" value={dash(s?.avg_pct_viewed, (n) => `${n.toFixed(0)}%`)} hint={s && !s.has_analytics ? "No analytics yet" : undefined} icon={<Percent className="h-4 w-4" />} />
      </div>

      {s && !s.analytics_connected && (
        <div className="mt-4">
          <NotConnected what="YouTube Analytics" phase={6}>
            Views, subscribers and retention will appear once your channel is connected. Nothing is estimated in the meantime.
          </NotConnected>
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Production status" className="lg:col-span-2" right={<Link to="/agents" className="text-xs text-accent-violet hover:underline">Agent monitoring</Link>}>
          {runs.data && <RunList runs={runs.data} emptyText="Start a trend discovery run to see the agents work through each stage." />}
        </Card>
        <Card title="System readiness">
          <div className="text-3xl font-semibold text-white">
            {ready}<span className="text-lg text-zinc-500">/{total}</span>
          </div>
          <p className="mt-1 text-sm text-zinc-400">integrations ready</p>
          <ul className="mt-4 space-y-2">
            {integrations.data?.slice(0, 8).map((i) => (
              <li key={i.key} className="flex items-center justify-between text-sm">
                <span className="text-zinc-300">{i.name}</span>
                <Badge>{i.status}</Badge>
              </li>
            ))}
          </ul>
          <Link to="/settings" className="mt-4 inline-block text-xs text-accent-violet hover:underline">All integrations →</Link>
        </Card>
      </div>

      <Card title="Latest trending topics" className="mt-6" right={<Link to="/trends" className="text-xs text-accent-violet hover:underline">Trend discovery</Link>}>
        {s && s.latest_topics.length === 0 ? (
          <Empty title="No topics discovered yet">The Trend Discovery agent is built in Phase 2. Topics it finds will appear here.</Empty>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {s?.latest_topics.map((t) => (
              <li key={t.id} className="rounded-lg border border-ink-700 bg-ink-850 p-4">
                <div className="text-sm font-medium text-zinc-100">{t.title}</div>
                <div className="mt-2 flex items-center gap-2 text-xs text-zinc-500">
                  <Badge tone="blue">{t.source_platform}</Badge>
                  {t.trend_score !== null && <span>score {t.trend_score.toFixed(0)}</span>}
                  <span className="ml-auto">{ago(t.discovered_at)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
