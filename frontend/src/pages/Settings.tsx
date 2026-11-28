import { useEffect, useState } from "react";
import { ExternalLink, Save } from "lucide-react";
import { patch, useApi, type Integration } from "../api";
import { Badge, Card, ErrorBox, Loading, PageHeader } from "../components/ui";

type Val = string | number | boolean | string[];
interface Spec { key: string; default: Val; type: string; description: string; choices: string[] | null; min: number | null; max: number | null }
interface SettingsResp { values: Record<string, Val>; schema: Spec[] }
interface Budget { spent_today_usd: number; spent_month_usd: number; daily_cap_usd: number; monthly_cap_usd: number }

const GROUPS: { title: string; keys: string[] }[] = [
  { title: "Production", keys: ["daily_video_target", "video_duration_seconds", "animation_style", "voice_personality", "voice_speed", "music_source", "min_quality_score"] },
  { title: "Publishing", keys: ["auto_publish", "publishing_times", "publishing_timezone"] },
  { title: "Automation", keys: ["autopilot_enabled", "trend_discovery_interval_hours", "max_stage_attempts"] },
  { title: "Research", keys: ["research_batch_size", "idea_backlog_size", "min_idea_score", "topic_cooldown_days", "rss_feeds", "reddit_subreddits"] },
  { title: "Budget & usage", keys: ["max_llm_calls_per_day", "max_daily_budget_usd", "max_monthly_budget_usd"] },
];

const TIER_LABEL = { free: "Free", free_tier: "Free tier (limited)", paid: "Paid" } as const;

export default function Settings() {
  const s = useApi<SettingsResp>("/settings");
  const integrations = useApi<Integration[]>("/integrations");
  const budget = useApi<Budget>("/budget", 30000);
  const [form, setForm] = useState<Record<string, Val>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => { if (s.data) setForm(s.data.values); }, [s.data]);

  if (s.error) return <ErrorBox error={s.error} />;
  if (!s.data || !Object.keys(form).length) return <Loading />;
  const specs = Object.fromEntries(s.data.schema.map((x) => [x.key, x]));
  const changed = Object.fromEntries(Object.entries(form).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(s.data!.values[k])));

  const save = async () => {
    setMsg(null);
    try {
      await patch("/settings", changed);
      setMsg({ ok: true, text: "Settings saved." });
      s.reload();
      budget.reload();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };

  return (
    <>
      <PageHeader title="Settings" subtitle="Production behaviour, publishing, automation, budget and API credentials."
        actions={<button className="btn-primary" disabled={!Object.keys(changed).length} onClick={save}><Save className="h-4 w-4" /> Save changes</button>} />
      {msg && <div className={`mb-4 rounded-lg border px-4 py-2 text-sm ${msg.ok ? "border-emerald-500/30 text-emerald-300" : "border-red-500/30 text-red-300"}`}>{msg.text}</div>}

      <div className="grid gap-6 lg:grid-cols-2">
        {GROUPS.map((g) => (
          <Card key={g.title} title={g.title} right={g.title === "Budget & usage" && budget.data ? <span className="text-xs text-zinc-400">Spent today ${budget.data.spent_today_usd.toFixed(2)} · this month ${budget.data.spent_month_usd.toFixed(2)}</span> : undefined}>
            <div className="space-y-4">
              {g.keys.map((k) => <Field key={k} spec={specs[k]} value={form[k]} onChange={(v) => setForm({ ...form, [k]: v })} />)}
            </div>
            {g.title === "Publishing" && form.auto_publish === true && <p className="mt-3 text-xs text-amber-300">Auto-publish uploads videos that pass QC without your review. Keep it off until quality has been consistent.</p>}
          </Card>
        ))}
      </div>

      <Card title="API credentials & integrations" className="mt-6">
        <p className="mb-4 text-sm text-zinc-400">
          Credentials are read from environment variables (the <code className="text-zinc-300">.env</code> file) and are never stored in the database or shown here.
          To connect a service, add its variables to <code className="text-zinc-300">.env</code> and restart the stack. See <code className="text-zinc-300">docs/API_REQUIREMENTS.md</code> for step-by-step setup.
        </p>
        {integrations.data && (
          <div className="-mx-5 overflow-x-auto">
            <table className="w-full">
              <thead><tr className="border-b border-ink-700"><th className="th">Service</th><th className="th">Cost</th><th className="th">Phase</th><th className="th">Credentials</th><th className="th">Status</th></tr></thead>
              <tbody className="divide-y divide-ink-700/60">
                {integrations.data.map((i) => (
                  <tr key={i.key} className="align-top">
                    <td className="td">
                      <div className="flex items-center gap-1 font-medium text-zinc-100">{i.name}{i.docs_url && <a href={i.docs_url} target="_blank" rel="noreferrer" className="text-zinc-500 hover:text-zinc-300"><ExternalLink className="h-3.5 w-3.5" /></a>}{i.optional && <span className="text-xs font-normal text-zinc-500">(optional)</span>}{i.active_llm_provider && <Badge tone="violet">active AI provider</Badge>}</div>
                      <div className="text-xs text-zinc-500">{i.purpose}</div>
                      {i.notes && <div className="mt-1 max-w-md text-xs text-zinc-400">{i.notes}</div>}
                    </td>
                    <td className="td"><Badge tone={i.cost_tier === "free" ? "green" : i.cost_tier === "paid" ? "red" : "amber"}>{TIER_LABEL[i.cost_tier]}</Badge></td>
                    <td className="td text-zinc-400">{i.phase}</td>
                    <td className="td text-xs">
                      {i.env_vars.length === 0 && i.binary_found === null && <span className="text-zinc-500">None needed</span>}
                      {i.env_vars.map((v) => <div key={v} className={i.missing_env_vars.includes(v) ? "text-zinc-500" : "text-emerald-300"}><code>{v}</code> {i.missing_env_vars.includes(v) ? "not set" : "set"}</div>)}
                      {i.binary_found !== null && <div className={i.binary_found ? "text-emerald-300" : "text-zinc-500"}>binary {i.binary_found ? "found" : "not found"}</div>}
                    </td>
                    <td className="td"><Badge>{i.status}</Badge></td>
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

function Field({ spec, value, onChange }: { spec: Spec; value: Val; onChange: (v: Val) => void }) {
  if (!spec) return null;
  const label = spec.key.replace(/_/g, " ").replace(/\busd\b/, "(USD)");
  return (
    <label className="block">
      <div className="flex items-center justify-between">
        <span className="text-sm capitalize text-zinc-200">{label}</span>
        {spec.type === "bool" && (
          <button type="button" role="switch" aria-checked={value === true} onClick={() => onChange(!value)}
            className={`relative h-5 w-9 rounded-full transition-colors ${value ? "bg-accent-violet" : "bg-ink-600"}`}>
            <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all ${value ? "left-[1.125rem]" : "left-0.5"}`} />
          </button>
        )}
      </div>
      <div className="text-xs text-zinc-500">{spec.description}</div>
      {spec.type !== "bool" && (
        <div className="mt-1.5">
          {spec.choices ? (
            <select className="input" value={String(value)} onChange={(e) => onChange(e.target.value)}>
              {spec.choices.map((c) => <option key={c} value={c}>{c.replace(/_/g, " ")}</option>)}
            </select>
          ) : spec.type === "list" ? (
            <input className="input" value={(value as string[] | undefined)?.join(", ") ?? ""} onChange={(e) => onChange(e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} />
          ) : spec.type === "int" || spec.type === "float" ? (
            <input className="input" type="number" step={spec.type === "float" ? "0.1" : "1"} min={spec.min ?? undefined} max={spec.max ?? undefined}
              value={value as number} onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))} />
          ) : (
            <input className="input" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
          )}
        </div>
      )}
    </label>
  );
}
