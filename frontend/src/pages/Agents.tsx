import { useState } from "react";
import { Play } from "lucide-react";
import { patch, post, useApi, type AgentInfo, type Run } from "../api";
import { Badge, Card, ErrorBox, PageHeader, ago } from "../components/ui";
import { RunList } from "../components/RunList";

export default function Agents() {
  const agents = useApi<AgentInfo[]>("/agents", 5000);
  const runs = useApi<Run[]>("/pipeline-runs?limit=15", 5000);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const toggle = async (a: AgentInfo) => {
    await patch(`/agents/${a.key}`, { enabled: !a.enabled });
    agents.reload();
  };
  const start = async (kind: string) => {
    setBusy(true);
    try {
      const r = await post<Run>("/pipeline-runs", { kind });
      setMsg(`${kind} run #${r.id} queued`);
      runs.reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const list = agents.data ?? [];
  const core = list.filter((a) => a.is_agent);
  const services = list.filter((a) => !a.is_agent);

  return (
    <>
      <PageHeader
        title="Agent Monitoring"
        subtitle="Live state of the 12 agents and every pipeline run. Statistics come only from recorded executions."
        actions={<>
          <button className="btn-ghost" disabled={busy} onClick={() => start("analytics")}><Play className="h-4 w-4" /> Analytics run</button>
          <button className="btn-primary" disabled={busy} onClick={() => start("discovery")}><Play className="h-4 w-4" /> Discovery run</button>
        </>}
      />
      {msg && <div className="mb-4 rounded-lg border border-ink-600 bg-ink-850 px-4 py-2 text-sm text-zinc-300">{msg}</div>}
      {agents.error && <ErrorBox error={agents.error} />}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {[...core, ...services].map((a, idx) => (
          <div key={a.key} className="card animate-fadein flex flex-col p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="text-xs text-zinc-500">{a.is_agent ? `Agent ${idx + 1}` : "Integration stage"} · Phase {a.phase}</div>
                <div className="mt-0.5 font-medium text-white">{a.name}</div>
              </div>
              <span className={`mt-1 inline-flex items-center gap-1.5 text-xs ${a.state === "online" ? "text-emerald-300" : "text-zinc-400"}`}>
                <span className={`h-2 w-2 rounded-full ${a.state === "online" ? "bg-emerald-400" : "bg-zinc-600"}`} />{a.state}
              </span>
            </div>
            <p className="mt-2 line-clamp-2 text-sm text-zinc-400" title={a.description}>{a.description}</p>
            <div className="mt-2 text-xs text-amber-300/80">{a.state === "offline" ? a.state_reason : ""}</div>
            <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
              <dt className="text-zinc-500">Current task</dt><dd className="text-right text-zinc-300">{a.current_task ?? "Idle"}</dd>
              <dt className="text-zinc-500">Last execution</dt><dd className="text-right text-zinc-300">{ago(a.last_execution)}</dd>
              <dt className="text-zinc-500">Success rate</dt><dd className="text-right tabular-nums text-zinc-300">{a.success_rate === null ? "No runs yet" : `${(a.success_rate * 100).toFixed(0)}% of ${a.executions_finished}`}</dd>
              <dt className="text-zinc-500">Errors</dt><dd className="text-right tabular-nums text-zinc-300">{a.failures}</dd>
              <dt className="text-zinc-500">Processing time</dt><dd className="text-right tabular-nums text-zinc-300">{a.avg_duration_ms === null ? "—" : `${(a.avg_duration_ms / 1000).toFixed(1)}s avg`}</dd>
            </dl>
            {a.last_error && <p className="mt-3 line-clamp-2 rounded bg-ink-850 px-2 py-1 text-xs text-zinc-400" title={a.last_error}>Last message: {a.last_error}</p>}
            <div className="mt-auto flex items-center justify-between pt-4">
              <div className="flex flex-wrap gap-1">
                {a.uses_paid_api && <Badge tone="red">paid API</Badge>}
                {a.requires.map((r) => <Badge key={r} tone="zinc">{r}</Badge>)}
              </div>
              <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
                <input type="checkbox" className="accent-violet-500" checked={a.enabled} onChange={() => toggle(a)} /> Enabled
              </label>
            </div>
          </div>
        ))}
      </div>
      <Card title="Pipeline runs" className="mt-6">
        {runs.data && <RunList runs={runs.data} emptyText="Start a discovery run above. In Phase 1 it will stop at the first agent and say why." />}
      </Card>
    </>
  );
}
