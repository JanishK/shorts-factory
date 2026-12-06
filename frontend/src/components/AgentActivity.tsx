import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, ChevronRight, Clock, Loader2 } from "lucide-react";
import type { ComponentType } from "react";
import { useApi, type ActivityItem, type AgentActivity } from "../api";
import { ago } from "./ui";

type Col = { key: keyof Omit<AgentActivity, "agent">; label: string; icon: ComponentType<{ className?: string }>; tone: string; empty: string };
const COLS: Col[] = [
  { key: "review", label: "Needs your review", icon: AlertTriangle, tone: "text-amber-300", empty: "Nothing waiting on you." },
  { key: "working", label: "Working now", icon: Loader2, tone: "text-accent", empty: "Not working on anything right now." },
  { key: "queued", label: "Queued", icon: Clock, tone: "text-zinc-300", empty: "Nothing queued." },
  { key: "done", label: "Done recently", icon: CheckCircle2, tone: "text-emerald-300", empty: "Nothing finished yet." },
];

function Item({ it }: { it: ActivityItem }) {
  return (
    <li>
      <Link to={it.link} className="flex min-h-[44px] items-center gap-2 rounded-[10px] px-2.5 py-2 transition-colors hover:bg-ink-800">
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] text-fg">{it.title}</span>
          <span className="block truncate text-[11px] text-zinc-500">
            {it.stage.replace(/_/g, " ")} · {ago(it.at)}{it.error ? ` · ${it.error}` : ""}
          </span>
        </span>
        <ChevronRight className="h-4 w-4 shrink-0 text-zinc-600" />
      </Link>
    </li>
  );
}

export function AgentActivityPanel({ agentKey }: { agentKey: string }) {
  const a = useApi<AgentActivity>(`/agents/${agentKey}/activity`, 5000);
  if (a.error) return <p className="mt-4 text-xs text-red-300">Could not load activity.</p>;
  if (!a.data) return <p className="mt-4 text-xs text-zinc-500">Loading activity…</p>;
  return (
    <div className="mt-5 grid gap-3 sm:grid-cols-2">
      {COLS.map((c) => {
        const items = a.data![c.key];
        return (
          <section key={c.key} className="rounded-xl border border-ink-700 bg-ink-850 p-2">
            <h4 className={`flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium ${c.tone}`}>
              <c.icon className={`h-3.5 w-3.5 ${c.key === "working" && items.length ? "animate-spin" : ""}`} />
              {c.label} <span className="text-zinc-500">({items.length})</span>
            </h4>
            {items.length ? <ul>{items.map((it) => <Item key={it.id} it={it} />)}</ul>
              : <p className="px-2.5 pb-2 text-xs text-zinc-500">{c.empty}</p>}
          </section>
        );
      })}
    </div>
  );
}
