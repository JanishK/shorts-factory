import { useEffect, useState } from "react";
import { ExternalLink, Save } from "lucide-react";
import { api, patch, post, useApi, type Integration } from "../api";
import { Badge, Card, ErrorBox, Loading, PageHeader } from "../components/ui";

type Val = string | number | boolean | string[];
interface Spec { key: string; default: Val; type: string; description: string; choices: string[] | null; min: number | null; max: number | null }
interface SettingsResp { values: Record<string, Val>; schema: Spec[] }
interface ChannelRow { id: number; name: string; niche: string | null; enabled: boolean; daily_upload_cap: number | null; scheduled_videos: number; uploaded_videos: number }
interface BatchResult { approved: { video_id: number; channel: string }[]; skipped: unknown[]; note: string }
interface YouTubeState { channels: ChannelRow[]; uploads_left_today: number; configured: boolean; missing: string[]; connected: boolean; channel_name: string | null; connected_at: string | null; quota_used_today: number; quota_limit: number; redirect_uri: string }
interface TikTokRow { id: number; name: string; enabled: boolean; posted: number; waiting: number; failed: number; last_error: string | null }
interface TikTokState { configured: boolean; missing: string[]; connected: boolean; channels: TikTokRow[]; redirect_uri: string }
interface Me { auth_enabled: boolean; logged_in: boolean; secret_key_set: boolean }
interface Budget { spent_today_usd: number; spent_month_usd: number; daily_cap_usd: number; monthly_cap_usd: number }

const GROUPS: { title: string; keys: string[] }[] = [
  { title: "Production", keys: ["daily_video_target", "video_duration_seconds", "animation_style", "voice_personality", "voice_speed", "music_source", "min_quality_score"] },
  { title: "Publishing", keys: ["auto_review", "auto_publish", "schedule_uploads", "publishing_times", "publishing_timezone", "upload_visibility", "synthetic_disclosure", "tiktok_post_mode", "tiktok_privacy"] },
  { title: "Marketing", keys: ["marketing_platforms", "marketing_square_cut"] },
  { title: "Learning", keys: ["experiment_min_samples", "auto_apply_learnings"] },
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
            {g.title === "Publishing" && form.auto_review === true && <p className="mt-3 text-xs text-zinc-400">Videos scoring {String(form.min_quality_score)} or more are approved and published automatically. Below that they get up to two automatic fixes, then are rejected. Change the score under Production.</p>}
            {g.title === "Publishing" && form.auto_publish === true && <p className="mt-3 text-xs text-amber-300">Auto-publish uploads videos that pass QC without your review. Keep it off until quality has been consistent.</p>}
          </Card>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <YouTubeCard />
        <TikTokCard />
        <AccessCard />
      </div>

      <Card title="API credentials & integrations" className="mt-6">
        <p className="mb-4 text-sm text-zinc-400">
          Credentials are read from environment variables (the <code className="text-zinc-300">.env</code> file) and are never stored in the database or shown here.
          To connect a service, add its variables to <code className="text-zinc-300">.env</code> and restart the stack. See <code className="text-zinc-300">docs/API_REQUIREMENTS.md</code> for step-by-step setup.
        </p>
        {integrations.data && (
          <div className="-mx-4 overflow-x-auto sm:-mx-5">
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

function YouTubeCard() {
  const yt = useApi<YouTubeState>("/integrations/youtube");
  const [err, setErr] = useState<string | null>(null);
  const params = new URLSearchParams(window.location.search);
  const result = params.get("youtube");
  const connect = async () => {
    setErr(null);
    try {
      const { url } = await api<{ url: string }>("/integrations/youtube/connect");
      window.location.href = url;
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  const [batchMsg, setBatchMsg] = useState<string | null>(null);
  const remove = async (id: number) => {
    await post(`/integrations/youtube/disconnect?channel_id=${id}`);
    yt.reload();
  };
  const update = async (id: number, body: Record<string, unknown>) => {
    setErr(null);
    try {
      await patch(`/channels/${id}`, body);
      yt.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  const publishAll = async () => {
    setErr(null);
    try {
      const r = await post<BatchResult>("/videos/publish-batch", {});
      setBatchMsg(r.note);
      yt.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  const d = yt.data;
  return (
    <Card title="YouTube channels" right={d ? <Badge>{d.connected ? "ready" : d.configured ? "not_connected" : "not_configured"}</Badge> : undefined}>
      {result === "connected" && <p className="mb-3 text-sm text-emerald-300">YouTube connected.</p>}
      {result === "error" && <p className="mb-3 text-sm text-red-300">Connecting failed: {params.get("reason")}</p>}
      {d && !d.configured && (
        <p className="text-sm text-zinc-400">Add {d.missing.map((m) => <code key={m} className="mr-1 text-zinc-300">{m}</code>)} to <code className="text-zinc-300">.env</code> and restart. The OAuth client's redirect URI must be <code className="text-zinc-300">{d.redirect_uri}</code>. Steps are in docs/API_REQUIREMENTS.md.</p>
      )}
      {d && d.configured && !d.connected && (
        <div className="space-y-3 text-sm text-zinc-400">
          <p>Sign in with the Google account that owns your channel. Shorts Factory asks to upload videos and read your channel and analytics; it never posts comments or changes other videos.</p>
          <button className="btn-primary" onClick={connect}>Connect YouTube</button>
        </div>
      )}
      {d && d.connected && (
        <div className="space-y-3 text-sm">
          <ul className="divide-y divide-ink-700">
            {d.channels.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2">
                <span className="min-w-[8rem] flex-1 text-zinc-200"><b>{c.name}</b><span className="ml-2 text-xs text-zinc-500">{c.uploaded_videos} uploaded, {c.scheduled_videos} scheduled</span></span>
                <label className="flex items-center gap-1 text-xs text-zinc-400">
                  <input type="checkbox" checked={c.enabled} onChange={(e) => update(c.id, { enabled: e.target.checked })} /> posting
                </label>
                <label className="flex items-center gap-1 text-xs text-zinc-400">
                  max / day
                  <input className="w-14 rounded bg-ink-800 px-1 py-0.5 text-zinc-200" type="number" min={0} max={100} placeholder="any"
                    defaultValue={c.daily_upload_cap ?? ""}
                    onBlur={(e) => e.target.value === "" ? update(c.id, { clear_cap: true }) : update(c.id, { daily_upload_cap: Number(e.target.value) })} />
                </label>
                <button className="btn-danger" onClick={() => remove(c.id)}>Disconnect</button>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" onClick={connect}>Add another channel</button>
            <button className="btn-primary" onClick={publishAll}>Approve and publish all waiting</button>
          </div>
          {batchMsg && <p className="text-xs text-emerald-300">{batchMsg}</p>}
          <div>
            <div className="flex justify-between text-xs text-zinc-500"><span>API quota used today (shared by all channels)</span><span>{d.quota_used_today.toLocaleString()} / {d.quota_limit.toLocaleString()} units, {d.uploads_left_today} upload(s) left today</span></div>
            <div className="mt-1 h-1.5 rounded-full bg-ink-700"><div className="h-1.5 rounded-full bg-accent-blue" style={{ width: `${Math.min(100, (100 * d.quota_used_today) / d.quota_limit)}%` }} /></div>
          </div>
          <p className="text-xs text-zinc-500">An upload costs 1,600 of Google's 10,000 daily units, so about 6 uploads a day fit across all channels together. Each video goes to one channel only. Pick the account's channel on Google's sign-in screen when adding another.</p>
        </div>
      )}
      {err && <p className="mt-2 text-sm text-red-300">{err}</p>}
    </Card>
  );
}

function TikTokCard() {
  const tt = useApi<TikTokState>("/integrations/tiktok");
  const [err, setErr] = useState<string | null>(null);
  const params = new URLSearchParams(window.location.search);
  const result = params.get("tiktok");
  const connect = async () => {
    setErr(null);
    try {
      const { url } = await api<{ url: string }>("/integrations/tiktok/connect");
      window.location.href = url;
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  const remove = async (id: number) => {
    await post(`/integrations/tiktok/disconnect?channel_id=${id}`);
    tt.reload();
  };
  const d = tt.data;
  return (
    <Card title="TikTok" right={d ? <Badge>{d.connected ? "ready" : d.configured ? "not_connected" : "not_configured"}</Badge> : undefined}>
      {result === "connected" && <p className="mb-3 text-sm text-emerald-300">TikTok connected.</p>}
      {result === "error" && <p className="mb-3 text-sm text-red-300">Connecting failed: {params.get("reason")}</p>}
      {d && !d.configured && (
        <p className="text-sm text-zinc-400">Add {d.missing.map((m) => <code key={m} className="mr-1 text-zinc-300">{m}</code>)} to <code className="text-zinc-300">.env</code> and restart. The app's redirect URI must be <code className="text-zinc-300">{d.redirect_uri}</code>.</p>
      )}
      {d && d.configured && !d.connected && (
        <div className="space-y-3 text-sm text-zinc-400">
          <p>Each approved Short is also sent to TikTok at the same time as its YouTube slot. Until TikTok approves the app, direct posts stay private; "inbox" mode sends them to your TikTok drafts instead.</p>
          <button className="btn-primary" onClick={connect}>Connect TikTok</button>
        </div>
      )}
      {d && d.connected && (
        <div className="space-y-3 text-sm">
          <ul className="divide-y divide-ink-700">
            {d.channels.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
                <span className="min-w-[8rem] flex-1 text-zinc-200"><b>{c.name}</b><span className="ml-2 text-xs text-zinc-500">{c.posted} sent, {c.waiting} waiting{c.failed ? `, ${c.failed} failed` : ""}</span></span>
                <button className="btn-danger" onClick={() => remove(c.id)}>Disconnect</button>
                {c.last_error && <p className="w-full text-xs text-amber-300">Last problem: {c.last_error}</p>}
              </li>
            ))}
          </ul>
          <p className="text-xs text-zinc-500">Mode and visibility are under Publishing settings. Captions use the video's title and hashtags, and every post is marked as AI-generated.</p>
        </div>
      )}
      {err && <p className="mt-2 text-sm text-red-300">{err}</p>}
    </Card>
  );
}

function AccessCard() {
  const me = useApi<Me>("/auth/me");
  const logout = async () => {
    await post("/auth/logout");
    window.location.reload();
  };
  if (!me.data) return null;
  return (
    <Card title="Dashboard access" right={<Badge tone={me.data.auth_enabled ? "green" : "amber"}>{me.data.auth_enabled ? "login on" : "login off"}</Badge>}>
      {me.data.auth_enabled ? (
        <div className="space-y-3 text-sm text-zinc-400">
          <p>The dashboard asks for your password. Sessions last 7 days.</p>
          <button className="btn-ghost" onClick={logout}>Log out</button>
        </div>
      ) : (
        <p className="text-sm text-amber-200/90">Anyone who can reach this dashboard can use it. Set <code>DASHBOARD_PASSWORD</code> in <code>.env</code> to require a login, especially before connecting YouTube.</p>
      )}
      {!me.data.secret_key_set && <p className="mt-3 text-xs text-zinc-500"><code>SECRET_KEY</code> is not set: logins reset on restart and YouTube cannot be connected (its token is encrypted with this key).</p>}
    </Card>
  );
}
