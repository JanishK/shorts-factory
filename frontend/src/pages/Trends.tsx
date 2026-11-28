import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { post, useApi, type Idea, type Topic } from "../api";
import { Badge, Card, Empty, ErrorBox, Loading, NotConnected, PageHeader } from "../components/ui";

const FILTERS = ["all", "pending", "approved", "rejected"] as const;

export default function Trends() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const topics = useApi<Topic[]>(`/topics${filter === "all" ? "" : `?decision=${filter}`}`, 15000);
  const ideas = useApi<Idea[]>("/ideas?status=proposed", 15000);
  const [busy, setBusy] = useState<string | null>(null);

  const decide = async (kind: "topics" | "ideas", id: number, decision: "approved" | "rejected") => {
    setBusy(`${kind}${id}`);
    try {
      await post(`/${kind}/${id}/decision`, { decision });
      topics.reload();
      ideas.reload();
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="Trend Discovery" subtitle="Subjects the agents found, how strongly they are trending, and the video ideas they recommend." />
      <div className="mb-6">
        <NotConnected what="Trend sources" phase={2}>
          Trend scanning (YouTube, Reddit, RSS, Wikipedia pageviews) and topic scoring are built in Phase 2. Approve and reject below already work on any topics in the database.
        </NotConnected>
      </div>

      <Card title="Recommended video ideas" className="mb-6">
        {ideas.data && ideas.data.length === 0 && <Empty title="No ideas waiting for review">The Viral Content Strategist will propose ranked ideas here, each with a score breakdown and its reasoning.</Empty>}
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
          <div className="-mx-5 overflow-x-auto">
            <table className="w-full">
              <thead><tr className="border-b border-ink-700"><th className="th">Subject</th><th className="th">Source</th><th className="th">Score</th><th className="th">Growth</th><th className="th">Research</th><th className="th">Decision</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-ink-700/60">
                {topics.data.map((t) => (
                  <tr key={t.id}>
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
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
