import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import { ChevronDown, Maximize2, Minus, Plus } from "lucide-react";
import type { AgentInfo, RenderProgress, Run } from "../api";
import { ago, renderText } from "./ui";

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

/** One distinct colour per status. `c` and `t` are CSS variable names (fill and text-safe variants). */
export const STATE_STYLE: Record<NodeState, { c: string; t: string; label: string }> = {
  idle: { c: "fg-3", t: "fg-3", label: "Idle" },
  queued: { c: "info", t: "info-text", label: "Queued" },
  running: { c: "working", t: "working-text", label: "Working" },
  done: { c: "success", t: "success-text", label: "Done" },
  failed: { c: "danger", t: "danger-text", label: "Failed" },
  waiting: { c: "warning", t: "warning-text", label: "Needs your review" },
  off: { c: "fg-3", t: "fg-3", label: "Off" },
};
export const rgbVar = (v: string, a?: number) => `rgb(var(--${v})${a === undefined ? "" : ` / ${a}`})`;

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

interface View { x: number; y: number; k: number }
const OY = 30;
const EDGE_COLORS: Record<string, string> = { idle: rgbVar("line-strong"), working: rgbVar("working"), waiting: rgbVar("warning"), done: rgbVar("success", 0.7), failed: rgbVar("danger") };
const LANES = ["1 · Discover and plan", "2 · Write and produce", "3 · Check, review and publish", "4 · Learn and improve"];
const MIN_K = 0.3, MAX_K = 2.5, PAD = 24;

export function AgentGraph({ agents, runs, render = [], titles = {}, selected, onSelect }: {
  agents: AgentInfo[]; runs: Run[]; render?: RenderProgress[]; titles?: Record<number, string>; selected: string | null; onSelect: (key: string) => void;
}) {
  const byKey = useMemo(() => Object.fromEntries(agents.map((a) => [a.key, a])), [agents]);
  const info = useMemo(() => deriveStates(agents, runs), [agents, runs]);
  const pos = Object.fromEntries(LAYOUT.map(([k, c, r]) => [k, { x: c * (W + GX), y: OY + r * (H + GY) }]));
  const width = 4 * (W + GX) + W, height = OY + 3 * (H + GY) + H;
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 });
  const [dragging, setDragging] = useState(false);
  const [touched, setTouched] = useState(false); // once the user moves the view, stop auto-fitting
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const moved = useRef(0);
  const pinch = useRef<{ d: number; k: number } | null>(null);


  // "Who is doing what": one row per run still in flight (plus the latest finished), naming the video and the agent working on it.
  const [showPanel, setShowPanel] = useState(true);
  const work = useMemo(() => {
    const nameOf = (k: string | null) => (k ? byKey[k]?.name ?? k.replace(/_/g, " ") : null);
    return runs.filter((r) => !["succeeded", "failed", "cancelled"].includes(r.status)).slice(0, 5).map((r) => {
      const cur = r.stages.find((x) => ["running", "retrying"].includes(x.status)) ?? r.stages.find((x) => ["pending", "queued", "waiting"].includes(x.status));
      const done = r.stages.filter((x) => x.status === "succeeded").length;
      const gate = r.status === "awaiting_approval";
      return {
        id: r.id, done, total: r.stages.length || 1, rp: r.video_id != null ? render.find((x) => x.video_id === r.video_id) ?? null : null,
        video: r.video_idea_id && titles[r.video_idea_id] ? titles[r.video_idea_id] : r.kind === "discovery" ? "Finding trending topics" : `Run #${r.id}`,
        kind: r.kind, agent: gate ? "Waiting for your approval" : nameOf(cur?.stage ?? r.current_stage) ?? "Starting", gate,
      };
    });
  }, [runs, titles, byKey, render]);
  const fit = useCallback(() => {
    const el = box.current; if (!el) return;
    const k = Math.max(MIN_K, Math.min(1.1, Math.min((el.clientWidth - 2 * PAD) / width, (el.clientHeight - 2 * PAD) / height)));
    setView({ k, x: (el.clientWidth - width * k) / 2, y: (el.clientHeight - height * k) / 2 });
  }, [width, height]);
  useEffect(() => {
    const el = box.current; if (!el) return;
    fit();
    const ro = new ResizeObserver(() => { if (!touched) fit(); });
    ro.observe(el); return () => ro.disconnect();
  }, [fit, touched]);

  const zoomAt = useCallback((cx: number, cy: number, factor: number) => {
    setTouched(true);
    setView((v) => {
      const k = Math.max(MIN_K, Math.min(MAX_K, v.k * factor));
      const f = k / v.k;
      return { k, x: cx - (cx - v.x) * f, y: cy - (cy - v.y) * f };
    });
  }, []);
  const center = () => { const r = box.current!.getBoundingClientRect(); return [r.width / 2, r.height / 2] as const; };

  // Wheel: pinch or ctrl/cmd + wheel zooms toward the cursor; plain wheel pans (trackpad two-finger scroll).
  useEffect(() => {
    const el = box.current; if (!el) return;
    const h = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * 0.01));
      else { setTouched(true); setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY })); }
    };
    el.addEventListener("wheel", h, { passive: false });
    return () => el.removeEventListener("wheel", h);
  }, [zoomAt]);

  const down = (e: React.PointerEvent) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    moved.current = 0; setDragging(true);
    if (pointers.current.size === 2) { const [a, b] = [...pointers.current.values()]; pinch.current = { d: Math.hypot(a.x - b.x, a.y - b.y), k: view.k }; }
  };
  const move = (e: React.PointerEvent) => {
    const prev = pointers.current.get(e.pointerId); if (!prev) return;
    const cur = { x: e.clientX, y: e.clientY };
    pointers.current.set(e.pointerId, cur);
    if (pointers.current.size === 2 && pinch.current) {
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y), r = box.current!.getBoundingClientRect();
      const target = pinch.current.k * (d / pinch.current.d);
      zoomAt((a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top, target / view.k);
      moved.current = 99; return;
    }
    const dx = cur.x - prev.x, dy = cur.y - prev.y;
    moved.current += Math.abs(dx) + Math.abs(dy);
    if (moved.current > 4) { if (!(e.currentTarget as HTMLElement).hasPointerCapture(e.pointerId)) (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); setTouched(true); setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy })); }
  };
  const up = (e: React.PointerEvent) => {
    pointers.current.delete(e.pointerId); pinch.current = null;
    if (!pointers.current.size) setDragging(false);
  };
  const reset = () => { setTouched(false); fit(); };

  // Orthogonal flow-chart connectors with rounded corners. Same row: straight arrow. Row wrap: down, across, down.
  const edgePath = (a: string, b: string) => {
    const p = pos[a], q = pos[b];
    if (p.y === q.y) return `M${p.x + W},${p.y + H / 2} H${q.x}`;
    const x1 = p.x + W / 2, y1 = p.y + H, x2 = q.x + W / 2, y2 = q.y, ym = y1 + GY / 2, r = 14, dir = x2 > x1 ? 1 : -1;
    return `M${x1},${y1} V${ym - r} Q${x1},${ym} ${x1 + dir * r},${ym} H${x2 - dir * r} Q${x2},${ym} ${x2},${ym + r} V${y2}`;
  };
  const active = (a: string, b: string) => {
    const sa = info[a]?.state, sb = info[b]?.state;
    return sb === "running" || sa === "running" || (sa === "done" && sb === "queued") || (a === "marketing" && b === REVIEW && sb === "waiting") || (a === REVIEW && sb === "queued" && sa === "waiting");
  };
  const edgeKind = (a: string, b: string) => {
    const sa = info[a]?.state, sb = info[b]?.state;
    if (sb === "waiting" || sa === "waiting") return active(a, b) ? "waiting" : "idle";
    if (sa === "failed" || sb === "failed") return "failed";
    if (active(a, b)) return "working";
    if (sa === "done" && sb === "done") return "done";
    return "idle";
  };
  const btn = "flex h-9 w-9 items-center justify-center rounded-lg text-fg transition active:scale-90 hover:bg-ink-800";

  return (
    <div className="relative">
      <div ref={box} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
        className={`relative h-[62vh] min-h-[380px] touch-none select-none overflow-hidden rounded-2xl bg-ink-850 bg-[radial-gradient(circle,rgb(var(--line-strong)/0.55)_1px,transparent_1px)] ${dragging ? "cursor-grabbing" : "cursor-grab"}`}
        style={{ backgroundSize: `${22 * view.k}px ${22 * view.k}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
        aria-label="Agent pipeline graph. Drag to pan, pinch or use the zoom buttons to zoom.">
        <div className="absolute left-0 top-0 origin-top-left will-change-transform"
          style={{ width, height, transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})`, transition: dragging ? "none" : "transform .35s cubic-bezier(.2,.8,.2,1)" }}>
          <svg className="pointer-events-none absolute inset-0 overflow-visible" width={width} height={height}>
            <defs>
              {Object.entries(EDGE_COLORS).map(([id, col]) => (
                <marker key={id} id={`arrow-${id}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M1,1 L9,5 L1,9 Z" style={{ fill: col, transition: "fill .5s" }} /></marker>
              ))}
            </defs>
            {EDGES.map(([a, b], i) => {
              const on = active(a, b), d = edgePath(a, b), kind = edgeKind(a, b), col = EDGE_COLORS[kind];
              return (
                <g key={a + b}>
                  <path d={d} pathLength={1} fill="none" strokeWidth={2} strokeLinecap="round" markerEnd={`url(#arrow-${kind})`}
                    className="draw-edge" style={{ stroke: col, strokeOpacity: kind === "idle" ? 1 : on ? 0.45 : 0.8, transition: "stroke .5s, stroke-opacity .5s", animationDelay: `${0.25 + i * 0.05}s` }} />
                  {on && (
                    <>
                      <path d={d} fill="none" strokeWidth={2.5} strokeLinecap="round" className="flow-edge" style={{ stroke: col }} />
                      <circle r={4.5} style={{ fill: col }}><animateMotion dur="1.8s" repeatCount="indefinite" path={d} /></circle>
                    </>
                  )}
                </g>
              );
            })}
          </svg>
          {LANES.map((t, r) => <div key={t} className="pointer-events-none absolute text-[11px] font-semibold uppercase tracking-wider text-zinc-500" style={{ left: 2, top: OY + r * (H + GY) - 20 }}>{t}</div>)}
          {LAYOUT.map(([key], i) => {
            const a = byKey[key], inf = info[key];
            if (!inf || (!a && key !== REVIEW)) return null;
            const st = STATE_STYLE[inf.state];
            const human = key === REVIEW;
            const kind = human ? "Human review" : a.is_agent ? "AI agent" : "Stage";
            const model = human ? "Requires approval" : a.requires.length ? a.requires.join(" · ") : "built-in";
            const live = inf.state === "running" || inf.state === "waiting";
            return (
              <motion.button key={key} initial={{ opacity: 0, scale: 0.9, y: 10 }} animate={{ opacity: 1, scale: 1, y: 0 }}
                transition={{ type: "spring", stiffness: 260, damping: 24, delay: i * 0.04 }} whileHover={human ? undefined : { y: -3 }} whileTap={human ? undefined : { scale: 0.97 }}
                onClick={() => { if (!human && moved.current <= 4) onSelect(key); }} disabled={human}
                data-s={inf.state} className={`gnode absolute rounded-xl border bg-ink-900 p-3 text-left shadow-card ${selected === key ? "outline outline-2 outline-offset-2 outline-accent" : ""} ${human ? "cursor-default" : ""}`}
                style={{ left: pos[key].x, top: pos[key].y, width: W, height: H, ["--c" as string]: `var(--${st.c})` }}>
                {live && <span className="pulse-ring pointer-events-none absolute inset-0 rounded-xl" />}
                <div className="gin"><div className={`${live ? "pulse-text " : ""}flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider`} style={{ color: rgbVar(st.t), transition: "color .5s" }}>
                  <span className={`h-2 w-2 rounded-full ${inf.state === "running" ? "animate-pulse" : ""}`} style={{ background: rgbVar(st.c), transition: "background .5s" }} />{kind}
                </div>
                <div className="mt-1 truncate text-[15px] font-semibold text-fg">{human ? "Review" : a.name}</div>
                <div className="truncate text-[11px] text-zinc-500">{model}</div>
                <div className="mt-0.5 truncate text-[11px] font-medium" style={{ color: rgbVar(st.t), transition: "color .5s" }}>{st.label}{inf.state === "running" || inf.state === "idle" ? "" : ` · ${inf.note}`}</div></div>
              </motion.button>
            );
          })}
        </div>
      </div>
      <div className="glass absolute bottom-16 right-3 z-10 w-[min(19rem,calc(100%-1.5rem))] rounded-xl shadow-pop" onPointerDown={(e) => e.stopPropagation()} onWheel={(e) => e.stopPropagation()}>
        <button className="flex w-full items-center justify-between px-3.5 py-2.5 text-left" onClick={() => setShowPanel((v) => !v)} aria-expanded={showPanel}>
          <span className="text-[13px] font-semibold text-fg">Now working <span className="font-normal text-zinc-500">· {work.length} video{work.length === 1 ? "" : "s"}</span></span>
          <ChevronDown className={`h-4 w-4 text-zinc-500 transition-transform ${showPanel ? "" : "-rotate-90"}`} />
        </button>
        {showPanel && (
          <ul className="max-h-56 space-y-2.5 overflow-y-auto px-3.5 pb-3">
            {work.length === 0 && <li className="text-xs text-zinc-500">No video is in production. Agents are idle.</li>}
            {work.map((w) => (
              <li key={w.id}>
                <div className="truncate text-[13px] font-medium text-fg">{w.video}</div>
                <div className="flex items-center gap-1.5 text-xs">
                  <span className={`h-1.5 w-1.5 rounded-full ${w.gate ? "" : "animate-pulse"}`} style={{ background: rgbVar(w.gate ? "warning" : "working") }} />
                  <span className="truncate" style={{ color: rgbVar(w.gate ? "warning-text" : "working-text") }}>{w.agent}</span>
                  <span className="ml-auto capitalize text-zinc-500">{w.kind}</span>
                </div>
                <div className="mt-1 h-1 overflow-hidden rounded-full bg-ink-800"><motion.div className="h-full rounded-full" style={{ background: rgbVar(w.gate ? "warning" : "working") }} initial={false} animate={{ width: `${w.rp && w.rp.state === "rendering" ? w.rp.percent : (w.done / w.total) * 100}%` }} transition={{ type: "spring", stiffness: 120, damping: 20 }} /></div>
                {w.rp && <div className="mt-1 truncate text-[11px] tabular-nums text-zinc-400">{renderText(w.rp)}</div>}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="glass absolute bottom-3 right-3 flex items-center gap-0.5 rounded-xl p-1 shadow-pop" onPointerDown={(e) => e.stopPropagation()}>
        <button className={btn} aria-label="Zoom out" onClick={() => zoomAt(...center(), 0.8)}><Minus className="h-4 w-4" /></button>
        <span className="w-11 text-center text-xs tabular-nums text-zinc-400">{Math.round(view.k * 100)}%</span>
        <button className={btn} aria-label="Zoom in" onClick={() => zoomAt(...center(), 1.25)}><Plus className="h-4 w-4" /></button>
        <span className="mx-0.5 h-5 w-px bg-ink-700" />
        <button className={btn} aria-label="Fit to screen" onClick={reset}><Maximize2 className="h-4 w-4" /></button>
      </div>
    </div>
  );
}
