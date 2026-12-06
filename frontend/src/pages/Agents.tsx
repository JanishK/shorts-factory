import { useState } from "react";
import { Play } from "lucide-react";
import { patch, post, useApi, type AgentInfo, type Idea, type RenderProgress, type Run } from "../api";
import { Modal } from "../components/ui/Modal";
import { Badge, Card, ErrorBox, PageHeader, ago } from "../components/ui";
import { RunList } from "../components/RunList";
import { AgentActivityPanel } from "../components/AgentActivity";
import { AgentGraph, STATE_STYLE, rgbVar } from "../components/AgentGraph";

export default function Agents() {
  const agents = useApi<AgentInfo[]>("/agents", 3000);
  const runs = useApi<Run[]>("/pipeline-runs?limit=15", 3000);
  const ideas = useApi<Idea[]>("/ideas?limit=200");
  const render = useApi<RenderProgress[]>("/render3d/progress", 3000);
  const titles = Object.fromEntries((ideas.data ?? []).map((i) => [i.id, i.topic_title || i.title]));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);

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
  const chosen = list.find((a) => a.key === sel) ?? null;

  return (
    <>
      <PageHeader
        title="Agent Monitoring"
        subtitle="The pipeline as a live map: what each agent is doing right now, and where the work is flowing."
        actions={<>
          <button className="btn-ghost" disabled={busy} onClick={() => start("analytics")}><Play className="h-4 w-4" /> Analytics run</button>
          <button className="btn-primary" disabled={busy} onClick={() => start("discovery")}><Play className="h-4 w-4" /> Discovery run</button>
        </>}
      />
      {msg && <div className="mb-4 rounded-lg border border-ink-600 bg-ink-850 px-4 py-2 text-sm text-zinc-300">{msg}</div>}
      {agents.error && <ErrorBox error={agents.error} />}
      <div className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-400">
        {(["running", "queued", "done", "waiting", "failed", "idle"] as const).map((k) => (
          <span key={k} className="inline-flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${k === "running" ? "animate-pulse" : ""}`} style={{ background: rgbVar(STATE_STYLE[k].c) }} />{STATE_STYLE[k].label}</span>
        ))}
        <span className="text-zinc-500">· tap an agent for details · lines glow where work is flowing</span>
      </div>
      <AgentGraph agents={list} runs={runs.data ?? []} render={render.data ?? []} titles={titles} selected={sel} onSelect={setSel} />
      <Modal open={!!chosen} onClose={() => setSel(null)} wide title={chosen?.name ?? ""}>
        {chosen && (<>
          <label className="mb-3 flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
            <input type="checkbox" className="accent-violet-500" checked={chosen.enabled} onChange={() => toggle(chosen)} /> Enabled
          </label>
          <p className="text-sm text-zinc-400">{chosen.description}</p>
          {chosen.state === "offline" && <p className="mt-2 text-xs text-amber-300/80">{chosen.state_reason}</p>}
          <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-xs sm:grid-cols-5">
            <div><dt className="text-zinc-500">Current task</dt><dd className="text-zinc-300">{chosen.current_task ?? "Idle"}</dd></div>
            <div><dt className="text-zinc-500">Last execution</dt><dd className="text-zinc-300">{ago(chosen.last_execution)}</dd></div>
            <div><dt className="text-zinc-500">Success rate</dt><dd className="tabular-nums text-zinc-300">{chosen.success_rate === null ? "No runs yet" : `${(chosen.success_rate * 100).toFixed(0)}% of ${chosen.executions_finished}`}</dd></div>
            <div><dt className="text-zinc-500">Errors</dt><dd className="tabular-nums text-zinc-300">{chosen.failures}</dd></div>
            <div><dt className="text-zinc-500">Avg time</dt><dd className="tabular-nums text-zinc-300">{chosen.avg_duration_ms === null ? "—" : `${(chosen.avg_duration_ms / 1000).toFixed(1)}s`}</dd></div>
          </dl>
          {chosen.last_error && <p className="mt-3 rounded bg-ink-850 px-2 py-1 text-xs text-zinc-400">Last message: {chosen.last_error}</p>}
          <AgentActivityPanel key={chosen.key} agentKey={chosen.key} />
          <div className="mt-3 flex flex-wrap gap-1">{chosen.uses_paid_api && <Badge tone="red">paid API</Badge>}{chosen.requires.map((r) => <Badge key={r} tone="zinc">{r}</Badge>)}</div>
        </>)}
      </Modal>
      <Card title="Pipeline runs" className="mt-6">
        {runs.data && <RunList runs={runs.data} onChange={runs.reload} emptyText="Start a discovery run above. In Phase 1 it will stop at the first agent and say why." />}
      </Card>
    </>
  );
}
