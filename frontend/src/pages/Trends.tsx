import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight, ExternalLink, Play } from "lucide-react";
import { post, useApi, type Idea, type Integration, type Run, type Topic } from "../api";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader } from "../components/ui";

interface Research {
  id: number; summary: string; best_angle: string | null; status: string; flags: string[];
  verified_facts: { claim: string }[]; speculative_claims: { claim: string }[];
  sources: { id: number; url: string; title: string | null; publisher: string | null; reliability: string }[];
}
const SOURCE_KEYS = ["wikipedia", "rss", "reddit", "youtube_data", "google_trends", "tiktok_creative_center"];

const FILTERS = ["all", "pending", "approved", "rejected"] as const;

export default function Trends() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const topics = useApi<Topic[]>(`/topics${filter === "all" ? "" : `?decision=${filter}`}`, 15000);
  const ideas = useApi<Idea[]>("/ideas?status=proposed", 15000);
  const approved = useApi<Idea[]>("/ideas?status=approved", 15000);
  const integrations = useApi<Integration[]>("/integrations");
  const [busy, setBusy] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const produce = async (idea: Idea) => {
    setBusy(`p${idea.id}`);
    try {
      const r = await post<Run>("/pipeline-runs", { kind: "production", video_idea_id: idea.id });
      setMsg(`Production run #${r.id} started for “${idea.title}”.`);
      approved.reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const decide = async (kind: "topics" | "ideas", id: number, decision: "approved" | "rejected") => {
    setBusy(`${kind}${id}`);
    try {
      await post(`/${kind}/${id}/decision`, { decision });
      topics.reload();
      ideas.reload();
      approved.reload();
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="Trend Discovery" subtitle="Subjects the agents found, how strongly they are trending, and the video ideas they recommend." />
      <div className="mb-6 flex flex-wrap gap-2">
        {integrations.data?.filter((i) => SOURCE_KEYS.includes(i.key)).map((i) => (
          <span key={i.key} title={i.notes} className="inline-flex items-center gap-2 rounded-lg border border-ink-700 bg-ink-900 px-3 py-1.5 text-xs text-zinc-300">
            {i.name.split(" (")[0]} <Badge>{i.implemented ? (i.status === "ready" ? "ready" : i.missing_env_vars.length ? "not configured" : i.status) : "unavailable"}</Badge>
          </span>
        ))}
      </div>
      {msg && <div className="mb-4 rounded-lg border border-ink-600 bg-ink-850 px-4 py-2 text-sm text-zinc-300">{msg}</div>}

      {approved.data && approved.data.length > 0 && (
        <Card title="Approved ideas ready for production" className="mb-6">
          <ul className="divide-y divide-ink-700/60">
            {approved.data.map((i) => (
              <li key={i.id} className="flex items-center gap-3 py-2.5 text-sm">
                <span className="w-10 text-lg font-semibold text-white">{i.score_total?.toFixed(0) ?? "—"}</span>
                <span className="flex-1 text-zinc-200">{i.title}</span>
                <button className="btn-primary" disabled={busy !== null} onClick={() => produce(i)}><Play className="h-4 w-4" /> Write script</button>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-zinc-500">With autopilot on, approved ideas are produced automatically up to the daily target. <Link to="/studio" className="text-accent-violet hover:underline">Scripts appear in Video Studio.</Link></p>
        </Card>
      )}

      <Card title="Recommended video ideas" className="mb-6">
        {ideas.data && ideas.data.length === 0 && <Empty title="No ideas waiting for review">Run trend discovery from the Dashboard. Ranked ideas appear here with a score breakdown and the reasoning.</Empty>}
        <ul className="space-y-3">
          {ideas.data?.map((i) => (
            <li key={i.id} className="flex flex-wrap items-start gap-4 rounded-lg border border-ink-700 bg-ink-850 p-4">
              <div className="w-14 text-center">
                <div className="text-2xl font-semibold text-white">{i.score_total?.toFixed(0) ?? "—"}</div>
                <div className="text-[10px] uppercase text-zinc-500">score</div>
              </div>
              <div className="min-w-0 flex-1">
                <div className="font-medium text-zinc-100">{i.title}</div>
                <div className="text-xs text-zinc-500">from “{i.topic_title}”</div>
                {i.rationale && <p className="mt-2 text-sm text-zinc-400">{i.rationale}</p>}
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {Object.entries(i.score_breakdown ?? {}).map(([k, v]) => (
                    <Badge key={k} tone="zinc">{`${k.replace(/_/g, " ")} ${v}`}</Badge>
                  ))}
                  {i.oversaturated && <Badge tone="amber">oversaturated</Badge>}
                  {i.needs_longer_format && <Badge tone="blue">needs longer format</Badge>}
                </div>
              </div>
              <div className="flex gap-2">
                <button className="btn-primary" disabled={busy !== null} onClick={() => decide("ideas", i.id, "approved")}>Approve</button>
                <button className="btn-danger" disabled={busy !== null} onClick={() => decide("ideas", i.id, "rejected")}>Reject</button>
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Card
        title="Trending subjects"
        right={
          <div className="flex gap-1">
            {FILTERS.map((f) => (
              <button key={f} onClick={() => setFilter(f)} className={`rounded-md px-2 py-1 text-xs capitalize ${filter === f ? "bg-ink-700 text-white" : "text-zinc-500 hover:text-zinc-300"}`}>{f}</button>
            ))}
          </div>
        }
      >
        {topics.error && <ErrorBox error={topics.error} />}
        {topics.loading && !topics.data && <Loading />}
        {topics.data && topics.data.length === 0 && <Empty title="No topics yet">Discovered subjects appear here with their source, trend score and growth.</Empty>}
        {topics.data && topics.data.length > 0 && (
          <div className="-mx-4 overflow-x-auto sm:-mx-5">
            <table className="w-full">
              <thead><tr className="border-b border-ink-700"><th className="th w-6" /><th className="th">Subject</th><th className="th">Source</th><th className="th">Score</th><th className="th">Growth</th><th className="th">Research</th><th className="th">Decision</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-ink-700/60">
                {topics.data.map((t) => (
                  <Fragment key={t.id}>
                  <tr>
                    <td className="td pr-0">
                      {t.research_status === "researched" && (
                        <button onClick={() => setOpen(open === t.id ? null : t.id)} className="text-zinc-500 hover:text-zinc-200" aria-label="Show research">
                          {open === t.id ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                        </button>
                      )}
                    </td>
                    <td className="td max-w-sm">
                      <div className="font-medium text-zinc-100">{t.title}</div>
                      {t.summary && <div className="line-clamp-1 text-xs text-zinc-500">{t.summary}</div>}
                    </td>
                    <td className="td">
                      <span className="inline-flex items-center gap-1">
                        <Badge tone="blue">{t.source_platform}</Badge>
                        {t.source_url && <a href={t.source_url} target="_blank" rel="noreferrer" className="text-zinc-500 hover:text-zinc-300"><ExternalLink className="h-3.5 w-3.5" /></a>}
                      </span>
                    </td>
                    <td className="td tabular-nums">{t.trend_score?.toFixed(0) ?? "—"}</td>
                    <td className="td tabular-nums">{t.growth_rate !== null ? `${t.growth_rate > 0 ? "+" : ""}${(t.growth_rate * 100).toFixed(0)}%` : "—"}</td>
                    <td className="td"><Badge>{t.research_status}</Badge></td>
                    <td className="td"><Badge>{t.decision}</Badge></td>
                    <td className="td">
                      <div className="flex justify-end gap-2">
                        <button className="btn-ghost" disabled={busy !== null || t.decision === "approved"} onClick={() => decide("topics", t.id, "approved")}>Approve</button>
                        <button className="btn-danger" disabled={busy !== null || t.decision === "rejected"} onClick={() => decide("topics", t.id, "rejected")}>Reject</button>
                      </div>
                    </td>
                  </tr>
                  {open === t.id && <tr><td colSpan={8} className="bg-ink-850 px-6 py-4"><ResearchView topicId={t.id} /></td></tr>}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

function ResearchView({ topicId }: { topicId: number }) {
  const r = useApi<Research[]>(`/topics/${topicId}/research`);
  if (!r.data) return <Loading />;
  if (!r.data.length) return <Empty title="No research record" />;
  const rec = r.data[r.data.length - 1];
  return (
    <div className="grid gap-4 text-sm lg:grid-cols-3">
      <div className="lg:col-span-2 space-y-3">
        <p className="text-zinc-300">{rec.summary}</p>
        {rec.best_angle && <p className="text-zinc-400"><span className="text-zinc-500">Angle:</span> {rec.best_angle}</p>}
        <div>
          <div className="text-xs uppercase tracking-wide text-emerald-400">Verified by 2+ independent sources</div>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-zinc-200">{rec.verified_facts.map((f, i) => <li key={i}>{f.claim}</li>)}</ul>
          {!rec.verified_facts.length && <p className="text-zinc-500">None</p>}
        </div>
        {rec.speculative_claims.length > 0 && (
          <div>
            <div className="text-xs uppercase tracking-wide text-amber-400">Not verified (never used in scripts)</div>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-zinc-400">{rec.speculative_claims.map((f, i) => <li key={i}>{f.claim}</li>)}</ul>
          </div>
        )}
        {rec.flags.length > 0 && <div className="flex flex-wrap gap-1">{rec.flags.map((f) => <Badge key={f} tone="amber">{f}</Badge>)}</div>}
      </div>
      <div>
        <div className="text-xs uppercase tracking-wide text-zinc-500">Sources</div>
        <ul className="mt-1 space-y-1.5">{rec.sources.map((s) => (
          <li key={s.id} className="flex items-center gap-2"><a href={s.url} target="_blank" rel="noreferrer" className="truncate text-accent-blue hover:underline">{s.publisher ?? s.url}</a><Badge tone={s.reliability === "high" ? "green" : s.reliability === "medium" ? "blue" : "zinc"}>{s.reliability}</Badge></li>
        ))}</ul>
      </div>
    </div>
  );
}
