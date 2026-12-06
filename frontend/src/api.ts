// Thin typed client for the FastAPI backend. Every page reads real data from here.
import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (res.status === 401 && path !== "/auth/login") window.dispatchEvent(new Event("sf:login-required"));
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const patch = <T,>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export const put = <T,>(path: string, body: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(body) });

/** Fetch + optional polling. Returns data, error, loading and a reload function. */
export function useApi<T>(path: string | null, pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);

  const load = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api<T>(path);
      if (alive.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    alive.current = true;
    setLoading(true);
    load();
    const id = pollMs ? window.setInterval(load, pollMs) : undefined;
    return () => {
      alive.current = false;
      if (id) window.clearInterval(id);
    };
  }, [load, pollMs]);

  return { data, error, loading, reload: load };
}

// ---------- Types (mirror backend responses) ----------
export interface Stage {
  id: number;
  stage: string;
  agent_name: string;
  sequence: number;
  status: string;
  attempt: number;
  max_attempts: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  next_attempt_at: string | null;
  cost_usd: number;
  output: Record<string, unknown> | null;
  logs?: { id: number; level: string; message: string; created_at: string }[];
}

export interface Run {
  id: number;
  kind: string;
  status: string;
  trigger: string;
  current_stage: string | null;
  error: string | null;
  video_idea_id: number | null;
  video_id: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  stages: Stage[];
}

export interface RenderProgress {
  key: string;
  video_id: number | null;
  state: "queued" | "checking" | "rendering" | "stalled";
  percent: number;
  frame: number;
  total: number;
  eta_s: number | null;
}

export interface AgentInfo {
  id: number;
  key: string;
  name: string;
  description: string;
  phase: number;
  enabled: boolean;
  is_agent: boolean;
  implemented: boolean;
  requires: string[];
  uses_paid_api: boolean;
  state: "online" | "offline";
  state_reason: string;
  current_task: string | null;
  last_execution: string | null;
  executions_finished: number;
  success_rate: number | null;
  failures: number;
  avg_duration_ms: number | null;
  last_error: string | null;
}

export interface Integration {
  key: string;
  name: string;
  purpose: string;
  cost_tier: "free" | "free_tier" | "paid";
  phase: number;
  env_vars: string[];
  missing_env_vars: string[];
  credentials_present: boolean | null;
  binary_found: boolean | null;
  implemented: boolean;
  optional: boolean;
  status: "ready" | "not_built" | "not_configured" | "missing_binary";
  notes: string;
  docs_url: string;
  used_by: string[];
  active_llm_provider: boolean | null;
}

export interface Topic {
  id: number;
  title: string;
  source_platform: string;
  source_url: string | null;
  summary: string | null;
  category: string | null;
  trend_score: number | null;
  growth_rate: number | null;
  platforms_seen: string[];
  research_status: string;
  decision: string;
  times_seen: number;
  discovered_at: string;
  ideas: Idea[];
}

export interface Idea {
  id: number;
  topic_id: number;
  title: string;
  angle: string | null;
  score_total: number | null;
  score_breakdown: Record<string, number>;
  rationale: string | null;
  oversaturated: boolean;
  needs_longer_format: boolean;
  status: string;
  topic_title?: string;
}

export interface Video {
  id: number;
  status: string;
  idea_title: string;
  chosen_title: string | null;
  duration_s: number | null;
  qc_score: number | null;
  decision_note?: string | null;
  animation_style: string | null;
  file_path: string | null;
  created_at: string;
}

export interface ActivityItem {
  id: number;
  run_id: number | null;
  title: string;
  stage: string;
  status: string;
  run_status: string;
  error: string | null;
  link: string;
  run_link: string | null;
  at: string;
}

export interface AgentActivity {
  agent: string;
  done: ActivityItem[];
  working: ActivityItem[];
  queued: ActivityItem[];
  review: ActivityItem[];
}
