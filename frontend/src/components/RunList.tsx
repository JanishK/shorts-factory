import { useMemo, useState, type ComponentType } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Ban, CheckCircle2, ChevronRight, Clock, Hourglass, Loader2, RotateCw, XCircle } from "lucide-react";
import { post, type Run, type Stage } from "../api";
import { Empty, ago } from "./ui";
import { Tabs } from "./ui/Tabs";
import { cn } from "../utils/format";

const RETRYABLE = new Set(["failed", "not_implemented", "not_connected", "disabled", "budget_exceeded"]);
const SEG: Record<string, string> = {
  succeeded: "bg-emerald-500", running: "bg-accent animate-pulse", pending: "bg-ink-700", retrying: "bg-amber-500 animate-pulse",
  failed: "bg-red-500", not_implemented: "bg-amber-500/50", not_connected: "bg-amber-500/50", disabled: "bg-amber-500/50", budget_exceeded: "bg-amber-500/50",
};

export function stripColor(status: string): string {
  return SEG[status] ?? "bg-ink-700";
}

type Pill = { icon: ComponentType<{ className?: string }>; cls: string; label: string; spin?: boolean };
const PILLS: Record<string, Pill> = {
  succeeded: { icon: CheckCircle2, cls: "bg-emerald-500/10 text-emerald-300", label: "Completed" },
  running: { icon: Loader2, cls: "bg-accent/10 text-accent", label: "Running", spin: true },
  queued: { icon: Clock, cls: "bg-ink-800 text-zinc-400", label: "Queued" },
  pending: { icon: Clock, cls: "bg-ink-800 text-zinc-400", label: "Pending" },
  retrying: { icon: RotateCw, cls: "bg-amber-500/10 text-amber-300", label: "Retrying", spin: true },
  awaiting_approval: { icon: Hourglass, cls: "bg-amber-500/10 text-amber-300", label: "Needs approval" },
  failed: { icon: XCircle, cls: "bg-red-500/10 text-red-300", label: "Failed" },
  blocked: { icon: AlertTriangle, cls: "bg-amber-500/10 text-amber-300", label: "Blocked" },
  cancelled: { icon: Ban, cls: "bg-ink-800 text-zinc-400", label: "Cancelled" },
};
export function StatusPill({ status }: { status: string }) {
  const p = PILLS[status] ?? { icon: Clock, cls: "bg-ink-800 text-zinc-400", label: status.replace(/_/g, " ") };
  const Icon = p.icon;
  return <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full py-0.5 pl-2 pr-2.5 text-xs font-medium", p.cls)}><Icon className={cn("h-3.5 w-3.5", p.spin && "animate-spin")} />{p.label}</span>;
}

function duration(r: Run): string {
  if (!r.started_at) return "—";
  const end = r.finished_at ? new Date(r.finished_at).getTime() : Date.now();
  const s = Math.max(0, Math.round((end - new Date(r.started_at).getTime()) / 1000));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}
const ACTIVE = new Set(["queued", "running", "retrying", "pending"]);
const ATTENTION = new Set(["failed", "blocked", "awaiting_approval"]);
type Filter = "all" | "active" | "attention" | "done";
const label = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** Pipeline runs as a responsive table: status pill, segmented progress with the current stage, duration, and an inline error callout with Retry. */
export function RunList({ runs, emptyText, filters = true, onChange }: { runs: Run[]; emptyText: string; filters?: boolean; onChange?: () => void }) {
  const [status, setStatus] = useState<Filter>("all");
  const [kind, setKind] = useState("all");
  const [busy, setBusy] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const kinds = useMemo(() => [...new Set(runs.map((r) => r.kind))], [runs]);
  const view = runs.filter((r) =>
    (kind === "all" || r.kind === kind) &&
    (status === "all" || (status === "active" && ACTIVE.has(r.status)) || (status === "attention" && ATTENTION.has(r.status)) || (status === "done" && r.status === "succeeded")));

  if (!runs.length) return <Empty title="No pipeline runs yet">{emptyText}</Empty>;

  const retry = async (run: Run, st: Stage) => {
    setBusy(run.id); setErr(null);
    try { await post(`/executions/${st.id}/retry`); onChange?.(); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); }
  };

  return (
    <div className="min-w-0">
      {filters && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <div className="no-scrollbar max-w-full overflow-x-auto">
            <Tabs<Filter> tabs={[{ id: "all", label: "All" }, { id: "active", label: "Active" }, { id: "attention", label: "Needs attention" }, { id: "done", label: "Completed" }]} value={status} onChange={setStatus} className="whitespace-nowrap" />
          </div>
          {kinds.length > 1 && (
            <select aria-label="Run type" value={kind} onChange={(e) => setKind(e.target.value)} className="input !w-auto !bg-ink-800 border-transparent py-1 pr-8 text-[13px] capitalize">
              <option value="all">All types</option>
              {kinds.map((k) => <option key={k} value={k}>{label(k)}</option>)}
            </select>
          )}
        </div>
      )}
      {err && <p className="mb-2 text-sm text-red-400">{err}</p>}
      {view.length === 0 ? <Empty title="No runs match these filters" /> : (
        <ul className="divide-y divide-ink-700/70 rounded-xl bg-ink-850">
          {view.map((r) => {
            const cur = r.stages.find((s) => ["running", "retrying"].includes(s.status)) ?? r.stages.find((s) => s.status !== "succeeded" && s.status !== "pending") ?? r.stages[r.stages.length - 1];
            const bad = r.stages.find((s) => RETRYABLE.has(s.status) && s.status !== "not_implemented");
            const done = r.stages.filter((s) => s.status === "succeeded").length;
            return (
              <li key={r.id} className="group">
                <Link to={`/runs/${r.id}`} className="grid min-w-0 grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2.5 px-4 py-3.5 transition-colors hover:bg-ink-800 md:grid-cols-[5rem_8rem_9rem_minmax(0,1fr)_4.5rem_5rem_1rem]">
                  <span className="flex items-baseline gap-2 md:contents">
                    <span className="text-sm font-medium tabular-nums text-zinc-500">#{r.id}</span>
                    <span className="text-sm font-medium capitalize text-fg">{label(r.kind)}</span>
                  </span>
                  <span className="justify-self-end md:justify-self-start"><StatusPill status={r.status} /></span>
                  <div className="col-span-2 min-w-0 md:col-span-1">
                    <div className="flex gap-1" role="img" aria-label={`${done} of ${r.stages.length} stages complete`}>
                      {r.stages.map((s) => <span key={s.id} title={`${s.agent_name}: ${s.status.replace(/_/g, " ")}`} className={cn("h-1.5 flex-1 rounded-full transition-colors", stripColor(s.status))} />)}
                    </div>
                    <div className="mt-1.5 truncate text-xs text-zinc-500">{cur ? <><span className="text-zinc-400">{cur.agent_name}</span> · {done}/{r.stages.length} stages</> : "No stages"}</div>
                  </div>
                  <span className="hidden text-right text-sm tabular-nums text-zinc-400 md:block" title="Duration">{duration(r)}</span>
                  <span className="hidden text-right text-sm text-zinc-500 md:block">{ago(r.created_at)}</span>
                  <ChevronRight className="hidden h-4 w-4 text-zinc-500 transition-transform group-hover:translate-x-0.5 md:block" />
                  <span className="col-span-2 -mt-1 flex gap-3 text-xs text-zinc-500 md:hidden">{duration(r)} · {ago(r.created_at)}</span>
                </Link>
                {(r.error || bad) && (
                  <div className="mx-4 mb-3.5 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    <span className="min-w-0 basis-[calc(100%-1.5rem)] break-words sm:flex-1 sm:basis-0">{r.error ?? bad?.error ?? "A stage needs attention."}</span>
                    {bad && <button onClick={() => retry(r, bad)} disabled={busy === r.id} className="inline-flex items-center gap-1 rounded-md bg-ink-900 px-2.5 py-1 font-medium text-fg shadow-card transition active:scale-95 disabled:opacity-50"><RotateCw className={cn("h-3 w-3", busy === r.id && "animate-spin")} />Retry {bad.agent_name}</button>}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
