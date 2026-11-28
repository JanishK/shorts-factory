import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, RotateCcw } from "lucide-react";
import { post, useApi, type Run } from "../api";
import { Badge, Card, ErrorBox, Loading, PageHeader, ago } from "../components/ui";
import { stripColor } from "../components/RunList";

const RETRYABLE = new Set(["failed", "not_implemented", "not_connected", "disabled", "budget_exceeded"]);

export default function RunDetail() {
  const { id } = useParams();
  const run = useApi<Run>(`/pipeline-runs/${id}`, 3000);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  const act = async (path: string) => {
    setErr(null);
    try {
      await post(path);
      run.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  if (run.error) return <ErrorBox error={run.error} />;
  if (!run.data) return <Loading />;
  const r = run.data;
  const active = !["succeeded", "failed", "cancelled"].includes(r.status);

  return (
    <>
      <Link to="/agents" className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-400 hover:text-zinc-200"><ArrowLeft className="h-4 w-4" /> Agent monitoring</Link>
      <PageHeader
        title={`Run #${r.id} · ${r.kind}`}
        subtitle={`Triggered ${r.trigger} · created ${ago(r.created_at)}`}
        actions={<>
          <Badge>{r.status}</Badge>
          {r.status === "awaiting_approval" && <button className="btn-primary" onClick={() => act(`/pipeline-runs/${r.id}/approve-publish`)}>Approve publishing</button>}
          {active && <button className="btn-danger" onClick={() => act(`/pipeline-runs/${r.id}/cancel`)}>Cancel run</button>}
        </>}
      />
      {err && <p className="mb-4 text-sm text-red-300">{err}</p>}
      {r.error && <div className="mb-6 rounded-lg border border-amber-500/30 bg-amber-500/5 px-4 py-3 text-sm text-amber-200">{r.error}</div>}
      <Card title="Stages">
        <ol className="relative space-y-3">
          {r.stages.map((s) => (
            <li key={s.id} className="rounded-lg border border-ink-700 bg-ink-850">
              <button className="flex w-full flex-wrap items-center gap-3 px-4 py-3 text-left" onClick={() => setOpen(open === s.id ? null : s.id)}>
                <span className={`h-2.5 w-2.5 rounded-full ${stripColor(s.status)}`} />
                <span className="w-6 text-xs text-zinc-500">{s.sequence + 1}</span>
                <span className="flex-1 text-sm font-medium text-zinc-100">{s.agent_name}</span>
                <Badge>{s.status}</Badge>
                <span className="w-24 text-right text-xs tabular-nums text-zinc-500">attempt {s.attempt}/{s.max_attempts}</span>
                <span className="w-16 text-right text-xs tabular-nums text-zinc-500">{s.duration_ms !== null ? `${s.duration_ms} ms` : ""}</span>
              </button>
              {(open === s.id || s.error) && (
                <div className="border-t border-ink-700 px-4 py-3 text-sm">
                  {s.error && <p className="text-amber-200/90">{s.error}</p>}
                  {s.next_attempt_at && s.status === "retrying" && <p className="text-xs text-zinc-400">Next attempt {new Date(s.next_attempt_at).toLocaleTimeString()}</p>}
                  {RETRYABLE.has(s.status) && (
                    <button className="btn-ghost mt-2" onClick={() => act(`/executions/${s.id}/retry`)}><RotateCcw className="h-3.5 w-3.5" /> Retry stage</button>
                  )}
                  {open === s.id && (
                    <>
                      <div className="mt-3 text-xs uppercase tracking-wide text-zinc-500">Logs</div>
                      {s.logs?.length ? (
                        <pre className="mt-1 max-h-64 overflow-auto rounded bg-ink-950 p-3 text-xs leading-relaxed text-zinc-400">
                          {s.logs.map((l) => `${new Date(l.created_at).toLocaleTimeString()}  ${l.level.toUpperCase().padEnd(5)} ${l.message}`).join("\n")}
                        </pre>
                      ) : <p className="mt-1 text-xs text-zinc-500">No logs yet.</p>}
                      {s.output && <><div className="mt-3 text-xs uppercase tracking-wide text-zinc-500">Output</div><pre className="mt-1 max-h-64 overflow-auto rounded bg-ink-950 p-3 text-xs text-zinc-400">{JSON.stringify(s.output, null, 2)}</pre></>}
                    </>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
      </Card>
    </>
  );
}
