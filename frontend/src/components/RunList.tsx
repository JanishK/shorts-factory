import { Link } from "react-router-dom";
import type { Run } from "../api";
import { Badge, Empty, ago } from "./ui";

/** Compact list of pipeline runs with a per-stage progress strip. */
export function RunList({ runs, emptyText }: { runs: Run[]; emptyText: string }) {
  if (!runs.length) return <Empty title="No pipeline runs yet">{emptyText}</Empty>;
  return (
    <ul className="divide-y divide-ink-700/60">
      {runs.map((r) => (
        <li key={r.id}>
          <Link to={`/runs/${r.id}`} className="flex flex-wrap items-center gap-3 py-3 hover:bg-ink-850/50">
            <span className="w-14 text-sm tabular-nums text-zinc-500">#{r.id}</span>
            <span className="w-24 text-sm capitalize text-zinc-200">{r.kind}</span>
            <Badge>{r.status}</Badge>
            <div className="flex flex-1 gap-1">
              {r.stages.map((s) => (
                <span key={s.id} title={`${s.agent_name}: ${s.status.replace(/_/g, " ")}`} className={`h-1.5 flex-1 rounded-full ${stripColor(s.status)}`} />
              ))}
            </div>
            <span className="w-20 text-right text-xs text-zinc-500">{ago(r.created_at)}</span>
          </Link>
          {r.error && <p className="-mt-1 pb-3 pl-[4.25rem] text-xs text-amber-300/80">{r.error}</p>}
        </li>
      ))}
    </ul>
  );
}

export function stripColor(status: string): string {
  switch (status) {
    case "succeeded": return "bg-emerald-400";
    case "running": case "pending": return "bg-blue-400 animate-pulse";
    case "retrying": return "bg-amber-400 animate-pulse";
    case "failed": return "bg-red-400";
    case "not_implemented": case "not_connected": case "disabled": case "budget_exceeded": return "bg-amber-500/60";
    default: return "bg-ink-600";
  }
}
