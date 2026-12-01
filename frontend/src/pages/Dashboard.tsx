import { useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Clapperboard, Eye, Film, Play, Settings as Cog, TrendingUp, Upload, UserPlus, Percent, Workflow } from "lucide-react";
import { post, useApi, type Integration, type Run, type Topic } from "../api";
import { Badge, Button, Card, Empty, ErrorBox, NotConnected, PageHeader, StatCard, ago } from "../components/ui";
import { QuickActions } from "../components/dashboard/QuickActions";
import { ActivityFeed } from "../components/dashboard/ActivityFeed";
import { currentUser } from "../config/brand";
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
        title={`${new Date().getHours() < 12 ? "Good morning" : new Date().getHours() < 18 ? "Good afternoon" : "Good evening"}, ${currentUser.name}`}
        subtitle="Here is what the production system is doing right now."
        actions={
          <Button onClick={startDiscovery} loading={starting} icon={<Play className="h-4 w-4" />}>Run trend discovery</Button>
        }
      />
      {msg && <div className="mb-4 rounded-xl bg-ink-900 px-4 py-2.5 text-sm text-fg shadow-card">{msg}</div>}
      {summary.error && <ErrorBox error={summary.error} />}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6 sm:gap-5">
        <StatCard label="Generated" value={dash(s?.videos_generated)} icon={<Film className="h-4 w-4" />} />
        <StatCard label="Published" value={dash(s?.videos_published)} icon={<Upload className="h-4 w-4" />} />
        <StatCard label="Awaiting approval" value={dash(s?.awaiting_approval)} icon={<CheckCircle2 className="h-4 w-4" />} />
        <StatCard label="Channel views" value={dash(s?.total_views)} compare={s && !s.has_analytics ? "No analytics yet" : undefined} icon={<Eye className="h-4 w-4" />} />
        <StatCard label="Subscribers gained" value={dash(s?.subscribers_gained)} compare={s && !s.has_analytics ? "No analytics yet" : undefined} icon={<UserPlus className="h-4 w-4" />} />
        <StatCard label="Avg % viewed" value={dash(s?.avg_pct_viewed, (n) => `${n.toFixed(0)}%`)} compare={s && !s.has_analytics ? "No analytics yet" : undefined} icon={<Percent className="h-4 w-4" />} />
      </div>

      {s && !s.analytics_connected && (
        <div className="mt-4">
          <NotConnected what="YouTube Analytics" phase={6}>
            Views, subscribers and retention will appear once your channel is connected. Nothing is estimated in the meantime.
          </NotConnected>
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Production status" className="lg:col-span-2" right={<Link to="/agents" className="text-xs text-accent hover:underline">Agent monitoring</Link>}>
          {runs.data && <RunList runs={runs.data} filters={false} emptyText="Start a trend discovery run to see the agents work through each stage." />}
        </Card>
        <Card title="System readiness">
          <div className="text-4xl font-semibold tracking-tight text-fg">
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
          <Link to="/settings" className="mt-4 inline-block text-xs text-accent hover:underline">All integrations →</Link>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Quick actions">
          <QuickActions actions={[
            { label: "Find trends", to: "/trends", icon: TrendingUp, hint: "Discover topics" },
            { label: "Open studio", to: "/studio", icon: Clapperboard, hint: "Scripts and renders" },
            { label: "Agent graph", to: "/agents", icon: Workflow, hint: "Live pipeline" },
            { label: "Settings", to: "/settings", icon: Cog, hint: "Keys and renderer" },
          ]} />
        </Card>
        <Card title="Recent activity" className="lg:col-span-2">
          {runs.data && runs.data.length ? (
            <ActivityFeed items={runs.data.slice(0, 5).map((r) => ({ id: r.id, icon: <Workflow className="h-4 w-4" />, text: <>Run #{r.id} · <span className="capitalize">{r.kind}</span> <Badge>{r.status}</Badge></>, who: "Pipeline", when: ago(r.created_at) }))} />
          ) : <Empty title="Nothing yet">Activity from the pipeline appears here.</Empty>}
        </Card>
      </div>

      <Card title="Latest trending topics" className="mt-6" right={<Link to="/trends" className="text-xs text-accent hover:underline">Trend discovery</Link>}>
        {s && s.latest_topics.length === 0 ? (
          <Empty title="No topics discovered yet">The Trend Discovery agent is built in Phase 2. Topics it finds will appear here.</Empty>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {s?.latest_topics.map((t) => (
              <li key={t.id} className="rounded-xl bg-ink-850 p-4">
                <div className="text-sm font-medium text-fg">{t.title}</div>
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
