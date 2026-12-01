import { useEffect, useMemo, useRef, useState } from "react";
import type { AgentInfo, Run } from "../api";
import { ago } from "./ui";

export type NodeState = "idle" | "queued" | "running" | "done" | "failed" | "waiting" | "off";

const W = 210, H = 92, GX = 60, GY = 54;
const REVIEW = "human_review";

// [key, column, row]. Rows follow the three pipelines; the snake wraps like the flow does.
const LAYOUT: [string, number, number][] = [
  ["trend_discovery", 0, 0], ["research", 1, 0], ["strategist", 2, 0],
  ["scriptwriter", 0, 1], ["animation_director", 1, 1], ["voiceover", 2, 1], ["video_production", 3, 1],
  ["quality_control", 0, 2], ["seo", 1, 2], ["marketing", 2, 2], [REVIEW, 3, 2], ["publishing", 4, 2],
  ["analytics", 0, 3], ["improvement", 1, 3],
];
const EDGES: [string, string][] = [
  ["trend_discovery", "research"], ["research", "strategist"], ["strategist", "scriptwriter"],
  ["scriptwriter", "animation_director"], ["animation_director", "voiceover"], ["voiceover", "video_production"],
  ["video_production", "quality_control"], ["quality_control", "seo"], ["seo", "marketing"],
  ["marketing", REVIEW], [REVIEW, "publishing"], ["publishing", "analytics"], ["analytics", "improvement"],
];

export const STATE_STYLE: Record<NodeState, { dot: string; ring: string; label: string; text: string }> = {
  idle: { dot: "bg-zinc-500", ring: "border-transparent", label: "Idle", text: "text-zinc-400" },
  queued: { dot: "bg-sky-500", ring: "border-transparent", label: "Queued", text: "text-sky-300" },
  running: { dot: "bg-accent animate-pulse", ring: "border-accent shadow-[0_0_0_4px_rgb(var(--accent)/0.12)]", label: "Working", text: "text-accent" },
  done: { dot: "bg-emerald-400", ring: "border-transparent", label: "Done", text: "text-emerald-300" },
  failed: { dot: "bg-red-400", ring: "border-red-500/50", label: "Failed", text: "text-red-300" },
  waiting: { dot: "bg-orange-400 animate-pulse", ring: "border-amber-500 shadow-[0_0_0_4px_rgb(var(--warning)/0.15)]", label: "Needs your review", text: "text-orange-300" },
  off: { dot: "bg-zinc-700", ring: "border-transparent opacity-60", label: "Off", text: "text-zinc-500" },
};

interface Info { state: NodeState; note: string }

/** Per-node state from the newest run stage of each agent (existing run data, nothing invented). */
export function deriveStates(agents: AgentInfo[], runs: Run[]): Record<string, Info> {
  const out: Record<string, Info> = {};
  const latest: Record<string, { status: string; at: string | null }> = {};
  for (const r of runs) { // runs arrive newest first
    for (const s of r.stages) {
      if (!latest[s.stage]) latest[s.stage] = { status: s.status, at: (s as { finished_at?: string | null }).finished_at ?? r.created_at };
    }
  }
  for (const a of agents) {
    const l = latest[a.key];
    let state: NodeState = "idle", note = "No runs yet";
    if (a.state === "offline" && !l) { state = "off"; note = a.state_reason; }
    else if (l) {
      const m: Record<string, NodeState> = { running: "running", retrying: "running", queued: "queued", pending: "queued",
        succeeded: "done", failed: "failed", blocked: "failed", not_implemented: "off", waiting: "queued" };
      state = m[l.status] ?? "idle";
      note = state === "done" ? `Finished ${ago(l.at)}` : state === "failed" ? "Last run failed" : state === "running" ? (a.current_task ?? "Working") : state === "queued" ? "Waiting its turn" : "Idle";
    }
    out[a.key] = { state, note };
  }
  const gate = latest["publishing"]?.status === "waiting" || runs.some((r) => r.status === "awaiting_approval");
  out[REVIEW] = gate ? { state: "waiting", note: "A video awaits approval" } : { state: "idle", note: "Nothing to approve" };
  if (gate && out["publishing"]) out["publishing"] = { state: "queued", note: "Held until you approve" };
  return out;
}

export function AgentGraph({ agents, runs, selected, onSelect }: {
  agents: AgentInfo[]; runs: Run[]; selected: string | null; onSelect: (key: string) => void;
}) {
  const byKey = useMemo(() => Object.fromEntries(agents.map((a) => [a.key, a])), [agents]);
  const info = useMemo(() => deriveStates(agents, runs), [agents, runs]);
  const pos = Object.fromEntries(LAYOUT.map(([k, c, r]) => [k, { x: c * (W + GX), y: r * (H + GY) }]));
  const width = 4 * (W + GX) + W, height = 3 * (H + GY) + H;
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useEffect(() => { // shrink to fit wide screens; on phones keep it readable and let it scroll sideways
    const el = box.current; if (!el) return;
    const fit = () => setScale(Math.max(0.72, Math.min(1, el.clientWidth / (width + 48))));
    fit(); const ro = new ResizeObserver(fit); ro.observe(el); return () => ro.disconnect();
  }, [width]);

  const edgePath = (a: string, b: string) => {
    const p = pos[a], q = pos[b];
    if (p.y === q.y) { const x1 = p.x + W, y1 = p.y + H / 2, x2 = q.x, y2 = q.y + H / 2, dx = (x2 - x1) / 2; return `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`; }
    // row wrap: leave the bottom of the source, enter the top of the target
    const x1 = p.x + W / 2, y1 = p.y + H, x2 = q.x + W / 2, y2 = q.y, dy = (y2 - y1) / 2;
    return `M${x1},${y1} C${x1},${y1 + dy} ${x2},${y2 - dy} ${x2},${y2}`;
  };
  const active = (a: string, b: string) => {
    const sa = info[a]?.state, sb = info[b]?.state;
    return sb === "running" || sa === "running" || (sa === "done" && sb === "queued") || (a === "marketing" && b === REVIEW && sb === "waiting") || (a === REVIEW && sb === "queued" && sa === "waiting");
  };

  return (
    <div ref={box} className="-mx-4 overflow-x-auto px-4 pb-2 sm:mx-0 sm:px-0">
      <div style={{ width: (width + 48) * scale, height: (height + 48) * scale }}>
      <div className="relative origin-top-left rounded-2xl bg-ink-850 bg-[radial-gradient(circle,rgb(var(--line-strong)/0.55)_1px,transparent_1px)] [background-size:22px_22px]"
        style={{ width: width + 48, height: height + 48, transform: `scale(${scale})` }}>
        <div className="absolute" style={{ left: 24, top: 24, width, height }}>
          <svg className="pointer-events-none absolute inset-0" width={width} height={height}>
            {EDGES.map(([a, b]) => {
              const on = active(a, b);
              const d = edgePath(a, b);
              return (
                <g key={a + b}>
                  <path d={d} fill="none" strokeWidth={2} className={on ? "stroke-accent/40" : "stroke-ink-600"} />
                  {on && <path d={d} fill="none" strokeWidth={2.5} strokeLinecap="round" className="flow-edge stroke-accent" />}
                </g>
              );
            })}
          </svg>
          {LAYOUT.map(([key]) => {
            const a = byKey[key], i = info[key];
            if (!i || (!a && key !== REVIEW)) return null;
            const st = STATE_STYLE[i.state];
            const human = key === REVIEW;
            const kind = human ? "Human review" : a.is_agent ? "AI agent" : "Stage";
            const model = human ? "Requires approval" : a.requires.length ? a.requires.join(" · ") : "built-in";
            return (
              <button key={key} onClick={() => !human && onSelect(key)} disabled={human}
                className={`absolute rounded-xl border bg-ink-900 p-3 text-left shadow-card transition-all active:scale-[.98] ${st.ring} ${selected === key ? "ring-2 ring-accent" : ""} ${human ? "cursor-default" : "hover:-translate-y-0.5"}`}
                style={{ left: pos[key].x, top: pos[key].y, width: W, height: H }}>
                <div className={`flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider ${human ? "text-amber-400" : "text-accent"}`}>
                  <span className={`h-2 w-2 rounded-full ${st.dot}`} />{kind}
                </div>
                <div className="mt-1 truncate text-[15px] font-semibold text-fg">{human ? "Review" : a.name}</div>
                <div className="truncate text-[11px] text-zinc-500">{model}</div>
                <div className={`mt-0.5 truncate text-[11px] font-medium ${st.text}`}>{st.label}{i.state === "running" || i.state === "idle" ? "" : ` · ${i.note}`}</div>
              </button>
            );
          })}
        </div>
      </div>
      </div>
    </div>
  );
}
