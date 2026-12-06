import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { ChevronDown } from "lucide-react";
import { Link } from "react-router-dom";
import { patch, post, put, useApi, type RenderProgress, type Run, type Video } from "../api";
import { Badge, Card, Empty, ErrorBox, PageHeader, Tabs, ago, renderText } from "../components/ui";

interface Script {
  id: number; version: number; hook: string; alt_hook: string | null; body: string; payoff: string;
  voiceover_text: string; word_count: number; est_duration_s: number; is_current: boolean; edited_by_human: boolean;
}
interface Direction { template?: string; emphasis?: string; number?: string; icon?: string; camera?: string; transition?: string }
interface Scene { id: number; order: number; start_s: number; end_s: number; narration_segment: string; visual_description: string; direction: Direction; render_status: string }
interface QcCheck { key: string; label: string; weight: number; passed: boolean; detail: string }
interface QcReport { score?: number; threshold?: number; checks?: QcCheck[]; not_checked?: string[] }
interface Asset { kind: string; source: string; license: string; attribution?: string }

const CHOICES = {
  template: ["title", "big_number", "icon", "mascot"],
  icon: ["planet", "star", "atom", "drop", "leaf", "bolt", "clock", "heart", "eye", "mountain", "wave", "question"],
  camera: ["static", "zoom_in", "zoom_out", "drift_up"],
  transition: ["cut", "fade", "slide_up", "pop"],
} as const;
interface Detail {
  video: Video & { qc_report: QcReport; titles: string[]; description: string | null; hashtags: string[]; keywords: string[]; thumbnail_path: string | null; assets: Asset[]; voice_personality: string | null; scheduled_for: string | null };
  publishing: { id: number; status: string; external_id: string | null; url: string | null; visibility: string; scheduled_for: string | null; published_at: string | null }[];
  topic: { title: string; source_url: string | null };
  idea: { title: string; angle: string | null };
  research: { summary: string; verified_facts: { claim: string }[]; flags: string[]; sources: { id: number; url: string; title: string | null; reliability: string }[] } | null;
  scripts: Script[];
  storyboard: { animation_style: string; scenes: Scene[] } | null;
  voiceover: { voice_personality: string; duration_s: number | null; file_path: string | null } | null;
  runs: Run[];
}

type TabId = "script" | "storyboard" | "research" | "quality" | "metadata" | "publishing";

export default function Studio() {
  const videos = useApi<Video[]>("/videos", 15000);
  const [params] = useSearchParams();
  const [selected, setSelected] = useState<number | null>(Number(params.get("video")) || null);
  const [listOpen, setListOpen] = useState(false);
  useEffect(() => {
    if (selected === null && videos.data?.length) setSelected(videos.data[0].id);
  }, [videos.data, selected]);
  const current = videos.data?.find((v) => v.id === selected);

  return (
    <>
      <PageHeader title="Video Studio" subtitle="Review each video, then dig into its script, storyboard, research and quality checks." />
      {videos.error && <ErrorBox error={videos.error} />}
      {videos.data && videos.data.length === 0 ? (
        <Card><Empty title="No videos produced yet">When a production run starts from an approved idea, its script, storyboard, voiceover and render show up here for review.</Empty></Card>
      ) : (
        <div className="grid min-w-0 gap-5 lg:grid-cols-[17rem_minmax(0,1fr)] xl:grid-cols-[19rem_minmax(0,1fr)]">
          {/* Phones and tablets: the list folds into one tappable row. Desktop: a slim sticky column. */}
          <aside className="min-w-0 lg:sticky lg:top-20 lg:self-start">
            <button onClick={() => setListOpen((o) => !o)} aria-expanded={listOpen}
              className="card flex w-full items-center justify-between gap-3 px-4 py-3 text-left lg:hidden">
              <span className="min-w-0">
                <span className="block text-xs text-zinc-500">Video {videos.data ? videos.data.findIndex((v) => v.id === selected) + 1 : ""} of {videos.data?.length ?? ""}</span>
                <span className="block truncate text-sm font-medium text-fg">{current?.chosen_title ?? current?.idea_title ?? "Select a video"}</span>
              </span>
              <ChevronDown className={`h-4 w-4 shrink-0 text-zinc-500 transition-transform ${listOpen ? "rotate-180" : ""}`} />
            </button>
            <div className={`${listOpen ? "mt-2 block" : "hidden"} lg:mt-0 lg:block`}>
              <div className="card max-h-[60vh] overflow-y-auto p-2 lg:max-h-[calc(100vh-8rem)]">
                <div className="hidden px-2 pb-1 pt-1 text-xs font-semibold uppercase tracking-wider text-zinc-500 lg:block">Videos</div>
                <ul className="space-y-0.5">
                  {videos.data?.map((v) => (
                    <li key={v.id}>
                      <button onClick={() => { setSelected(v.id); setListOpen(false); }} aria-current={selected === v.id}
                        className={`w-full rounded-[10px] px-3 py-2.5 text-left transition-colors ${selected === v.id ? "bg-accent/10" : "hover:bg-ink-800"}`}>
                        <div className={`line-clamp-2 text-[13px] font-medium leading-snug ${selected === v.id ? "text-accent" : "text-fg"}`}>{v.chosen_title ?? v.idea_title}</div>
                        <div className="mt-1.5 flex items-center gap-2 text-xs text-zinc-500"><Badge>{v.status}</Badge>{ago(v.created_at)}</div>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </aside>
          <div className="min-w-0">{selected !== null && <VideoDetail key={selected} id={selected} onChange={videos.reload} />}</div>
        </div>
      )}
    </>
  );
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl bg-ink-850 px-3.5 py-2.5">
      <div className="text-xs text-zinc-500">{label}</div>
      <div className="mt-0.5 truncate text-lg font-semibold tabular-nums text-fg">{value}</div>
    </div>
  );
}

function VideoDetail({ id, onChange }: { id: number; onChange: () => void }) {
  const d = useApi<Detail>(`/videos/${id}`, 10000);
  const [err, setErr] = useState<string | null>(null);
  const [rerendering, setRerendering] = useState(false);
  const render = useApi<RenderProgress[]>("/render3d/progress", 3000);
  const [tab, setTab] = useState<TabId>("script");
  if (d.error) return <ErrorBox error={d.error} />;
  if (!d.data) return <div className="space-y-4"><div className="skeleton h-64 w-full rounded-xl" /><div className="skeleton h-48 w-full rounded-xl" /></div>;
  const { video, research, scripts, storyboard, voiceover, runs } = d.data;
  const current = scripts.find((s) => s.is_current) ?? scripts[0];
  const passed = video.qc_report?.checks?.filter((c) => c.passed).length;
  const totalChecks = video.qc_report?.checks?.length;

  const decide = async (decision: "approved" | "rejected") => {
    setErr(null);
    try {
      await post(`/videos/${id}/decision`, { decision });
      d.reload();
      onChange();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  const busy = runs.some((r) => r.status === "queued" || r.status === "running");
  const editedScenes = storyboard?.scenes.some((s) => s.render_status === "pending") ?? false;
  const rerender = async () => {
    setErr(null);
    setRerendering(true);
    try {
      await post(`/videos/${id}/rerender`);
      d.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setRerendering(false);
    }
  };

  const tabs: { id: TabId; label: string }[] = [
    { id: "script", label: "Script" },
    { id: "storyboard", label: `Storyboard${storyboard ? ` (${storyboard.scenes.length})` : ""}` },
    { id: "research", label: "Research" },
    { id: "quality", label: "Quality" },
    ...(video.titles?.length > 0 ? [{ id: "metadata" as TabId, label: "Title and tags" }] : []),
    ...(d.data.publishing.length > 0 ? [{ id: "publishing" as TabId, label: "Publishing" }] : []),
  ];

  return (
    <div className="min-w-0 space-y-5">
      {/* Overview: the render next to the facts that matter, and the decision buttons */}
      <section className="card grid min-w-0 gap-5 p-4 sm:p-6 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)] md:gap-7">
        <div className="mx-auto w-full max-w-[15rem] md:mx-0">
          {video.file_path ? (
            <video key={`${video.file_path}-${video.qc_score}-${runs.length}`} controls playsInline preload="metadata"
              poster={video.thumbnail_path ? `/api/videos/${id}/cover?r=${runs.length}` : undefined}
              src={`/api/videos/${id}/file?r=${runs.length}`} className="aspect-[9/16] max-h-[60vh] w-full rounded-xl bg-black object-contain" />
          ) : (
            <div className="flex aspect-[9/16] items-center justify-center rounded-xl bg-ink-850 p-4 text-center text-xs text-zinc-500">Not rendered yet. The video appears here after production.</div>
          )}
        </div>
        <div className="flex min-w-0 flex-col">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h2 className="min-w-0 break-words text-xl font-semibold leading-snug tracking-tight text-fg sm:text-2xl">{video.chosen_title ?? d.data.idea.title}</h2>
            <Badge>{video.status}</Badge>
          </div>
          {d.data.idea.angle && <p className="mt-1.5 break-words text-sm text-zinc-400">{d.data.idea.angle}</p>}
          <div className="mt-4 grid grid-cols-2 gap-2.5 lg:grid-cols-4">
            <Fact label="Quality score" value={video.qc_score ?? "—"} />
            <Fact label="Duration" value={video.duration_s ? `${video.duration_s.toFixed(0)}s` : "—"} />
            <Fact label="Style" value={<span className="text-base capitalize">{(video.animation_style ?? "—").replace(/_/g, " ")}</span>} />
            <Fact label="Voice" value={<span className="text-base capitalize">{voiceover ? voiceover.voice_personality.replace(/_/g, " ") : "—"}</span>} />
          </div>
          {video.decision_note && <p className="mt-3 text-sm text-zinc-400">{video.decision_note}</p>}
          <div className="mt-auto flex flex-wrap items-center gap-2 pt-5">
            {video.status === "awaiting_approval" && (
              <>
                <button className="btn-primary" onClick={() => decide("approved")}>Approve for publishing</button>
                <button className="btn-danger" onClick={() => decide("rejected")}>Reject</button>
              </>
            )}
            {video.file_path && !busy && <button className="btn-ghost" disabled={rerendering} onClick={rerender}>{editedScenes ? "Re-render changed scenes" : "Re-render"}</button>}
            {busy && <Badge>rendering</Badge>}
          </div>
          {(() => {
            const rp = render.data?.find((x) => x.video_id === id);
            if (!rp) return null;
            return (
              <div className="mt-3" role="progressbar" aria-valuenow={rp.percent} aria-valuemin={0} aria-valuemax={100}>
                <div className="flex items-baseline justify-between text-xs">
                  <span className="text-zinc-300">{renderText(rp)}</span>
                  {rp.state === "rendering" && rp.total > 0 && <span className="tabular-nums text-zinc-500">{rp.frame.toLocaleString()} of {rp.total.toLocaleString()} frames</span>}
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-ink-800"><div className="h-full rounded-full bg-accent transition-all duration-700" style={{ width: `${rp.percent}%` }} /></div>
              </div>
            );
          })()}
          {err && <p className="mt-2 text-sm text-red-400">{err}</p>}
          {runs.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs">
              {runs.map((r) => <Link key={r.id} to={`/runs/${r.id}`} className="text-accent hover:underline">Run #{r.id} · {r.status.replace(/_/g, " ")}</Link>)}
            </div>
          )}
        </div>
      </section>

      {/* Details live in tabs so only one thing is on screen at a time */}
      <div className="no-scrollbar -mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <Tabs tabs={tabs} value={tab} onChange={setTab} className="whitespace-nowrap" />
      </div>
      <section className="card min-w-0 p-4 sm:p-6" key={tab}>
        {tab === "script" && (current ? <ScriptEditor script={current} onSaved={d.reload} version={`v${current.version}${current.edited_by_human ? " (edited)" : ""}`} /> : <Empty title="No script yet" />)}
        {tab === "storyboard" && (storyboard ? (
          <>
            <p className="mb-4 text-sm text-zinc-400">Animation style: <b className="capitalize text-fg">{storyboard.animation_style.replace(/_/g, " ")}</b></p>
            <ol className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
              {storyboard.scenes.map((sc) => <SceneCard key={sc.id} scene={sc} onSaved={d.reload} />)}
            </ol>
            {editedScenes && <p className="mt-4 text-xs text-amber-400">Scene changes are saved. Press “Re-render changed scenes” to apply them; unchanged scenes are reused.</p>}
          </>
        ) : <Empty title="No storyboard yet" />)}
        {tab === "research" && (research ? (
          <div className="min-w-0 space-y-5 text-sm">
            <p className="break-words leading-relaxed text-fg">{research.summary}</p>
            <div>
              <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">Verified facts</div>
              <ul className="space-y-2">{research.verified_facts.map((f, i) => <li key={i} className="flex gap-2 break-words text-zinc-400"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />{f.claim}</li>)}</ul>
            </div>
            {research.flags.length > 0 && <div className="flex flex-wrap gap-1.5">{research.flags.map((f) => <Badge key={f} tone="amber">{f}</Badge>)}</div>}
            <div>
              <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">Sources</div>
              <ul className="space-y-1.5">{research.sources.map((src) => (
                <li key={src.id} className="flex min-w-0 items-center gap-2"><a href={src.url} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate text-accent hover:underline">{src.title ?? src.url}</a><Badge tone="zinc">{src.reliability}</Badge></li>
              ))}</ul>
            </div>
          </div>
        ) : <Empty title="No research record attached" />)}
        {tab === "quality" && <QcBody report={video.qc_report} assets={video.assets ?? []} passed={passed} total={totalChecks} />}
        {tab === "metadata" && <MetadataCard video={video} onSaved={d.reload} />}
        {tab === "publishing" && (
          <ul className="space-y-2 text-sm">
            {d.data.publishing.map((p) => (
              <li key={p.id} className="flex min-w-0 flex-wrap items-center gap-2">
                <Badge>{p.status}</Badge><Badge tone="zinc">{p.visibility}</Badge>
                {p.url && <a href={p.url} target="_blank" rel="noreferrer" className="min-w-0 truncate text-accent hover:underline">{p.url}</a>}
                {p.scheduled_for && <span className="text-zinc-400">goes live {new Date(p.scheduled_for).toLocaleString()}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function MetadataCard({ video, onSaved }: { video: Detail["video"]; onSaved: () => void }) {
  const init = () => ({ chosen_title: video.chosen_title ?? video.titles[0] ?? "", description: video.description ?? "",
    hashtags: (video.hashtags ?? []).join(" "), keywords: (video.keywords ?? []).join(", ") });
  const [form, setForm] = useState(init);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => setForm(init()), [video.chosen_title, video.description]); // eslint-disable-line react-hooks/exhaustive-deps
  const locked = ["uploaded", "scheduled", "published"].includes(video.status);
  const save = async () => {
    setMsg(null);
    try {
      await put(`/videos/${video.id}/metadata`, { chosen_title: form.chosen_title, description: form.description,
        hashtags: form.hashtags.split(/[\s,]+/).filter(Boolean), keywords: form.keywords.split(",").map((k) => k.trim()).filter(Boolean) });
      setMsg({ ok: true, text: "Saved." });
      onSaved();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };
  return (
    <div>
      {locked && <p className="mb-3 text-xs text-zinc-500">Uploaded: edit in YouTube Studio.</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">Title</div>
          {video.titles.map((t) => (
            <label key={t} className="flex items-start gap-2 text-sm text-zinc-200">
              <input type="radio" disabled={locked} checked={form.chosen_title === t} onChange={() => setForm({ ...form, chosen_title: t })} className="mt-1" />{t}
            </label>
          ))}
          <input className="input" disabled={locked} maxLength={100} value={form.chosen_title} onChange={(e) => setForm({ ...form, chosen_title: e.target.value })} />
          <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">Hashtags</div>
          <input className="input" disabled={locked} value={form.hashtags} onChange={(e) => setForm({ ...form, hashtags: e.target.value })} />
          <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">Keywords</div>
          <input className="input" disabled={locked} value={form.keywords} onChange={(e) => setForm({ ...form, keywords: e.target.value })} />
        </div>
        <div>
          <div className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Description</div>
          <textarea className="input h-56 font-mono text-xs" disabled={locked} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
        </div>
      </div>
      {!locked && (
        <div className="mt-3 flex items-center gap-3">
          <button className="btn-primary" onClick={save}>Save metadata</button>
          {msg && <span className={`text-sm ${msg.ok ? "text-emerald-300" : "text-red-300"}`}>{msg.text}</span>}
        </div>
      )}
    </div>
  );
}

function QcBody({ report, assets, passed, total }: { report: QcReport; assets: Asset[]; passed?: number; total?: number }) {
  if (!report.checks) return <Empty title="Not checked yet">Quality Control scores the render out of 100 after it is produced.</Empty>;
  const ok = (report.score ?? 0) >= (report.threshold ?? 85);
  return (
    <div className="min-w-0">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Badge tone={ok ? "green" : "red"}>{`${report.score}/100`}</Badge>
        <span className="text-sm text-zinc-400">{passed} of {total} checks passed · pass mark {report.threshold ?? 85}</span>
      </div>
      <ul className="divide-y divide-ink-700/70 text-sm">
        {report.checks.map((c) => (
          <li key={c.key} className="flex gap-3 py-2.5">
            <span className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs ${c.passed ? "bg-emerald-500/15 text-emerald-400" : "bg-red-500/15 text-red-400"}`}>{c.passed ? "✓" : "✗"}</span>
            <span className="min-w-0 flex-1 break-words"><span className="font-medium text-fg">{c.label}</span><span className="block text-xs text-zinc-500">{c.detail}</span></span>
            <span className="text-xs tabular-nums text-zinc-500">{c.weight}</span>
          </li>
        ))}
      </ul>
      {report.not_checked && report.not_checked.length > 0 && (
        <p className="mt-3 text-xs text-zinc-500">Not checked automatically: {report.not_checked.join("; ")}.</p>
      )}
      {assets.length > 0 && (
        <div className="mt-5">
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-500">Assets and licences</div>
          <ul className="space-y-1 break-words text-xs text-zinc-400">
            {assets.map((a, k) => <li key={k}><b className="text-fg">{a.kind}</b>: {a.license}{a.attribution ? ` (credit: ${a.attribution})` : ""}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

function SceneCard({ scene, onSaved }: { scene: Scene; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<Direction>(scene.direction);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setForm(scene.direction), [scene]);
  const save = async () => {
    setErr(null);
    try {
      await patch(`/scenes/${scene.id}`, form);
      setEditing(false);
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  const dir = scene.direction;
  return (
    <li className="min-w-0 rounded-xl bg-ink-850 p-3.5 text-sm">
      <div className="flex justify-between text-xs text-zinc-500"><span>Scene {scene.order + 1}</span><span>{scene.start_s.toFixed(1)}s – {scene.end_s.toFixed(1)}s</span></div>
      <p className="mt-1 text-zinc-200">“{scene.narration_segment}”</p>
      {!editing ? (
        <>
          <p className="mt-2 text-zinc-400">On screen: <b className="text-zinc-200">{dir.number ? `${dir.number} · ` : ""}{dir.emphasis || "—"}</b></p>
          <div className="mt-2 flex flex-wrap gap-1">
            {[dir.template, dir.icon, dir.camera, dir.transition].filter(Boolean).map((x) => <Badge key={x} tone="zinc">{x!}</Badge>)}
            <Badge>{scene.render_status}</Badge>
          </div>
          <button className="mt-2 text-xs text-accent hover:underline" onClick={() => setEditing(true)}>Edit scene</button>
        </>
      ) : (
        <div className="mt-2 space-y-2">
          <label className="block text-xs text-zinc-500">On-screen text
            <input className="input mt-1" maxLength={60} value={form.emphasis ?? ""} onChange={(e) => setForm({ ...form, emphasis: e.target.value })} />
          </label>
          {form.template === "big_number" && (
            <label className="block text-xs text-zinc-500">Number (must be said in the narration)
              <input className="input mt-1" maxLength={14} value={form.number ?? ""} onChange={(e) => setForm({ ...form, number: e.target.value })} />
            </label>
          )}
          <div className="grid grid-cols-2 gap-2">
            {(Object.keys(CHOICES) as (keyof typeof CHOICES)[]).map((k) => (
              <label key={k} className="block text-xs capitalize text-zinc-500">{k}
                <select className="input mt-1" value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>
                  {CHOICES[k].map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
                </select>
              </label>
            ))}
          </div>
          {err && <p className="text-xs text-red-300">{err}</p>}
          <div className="flex gap-2">
            <button className="btn-primary" onClick={save}>Save</button>
            <button className="btn-ghost" onClick={() => { setEditing(false); setForm(scene.direction); }}>Cancel</button>
          </div>
        </div>
      )}
    </li>
  );
}

function ScriptEditor({ script, onSaved, version }: { script: Script; onSaved: () => void; version: string }) {
  const [form, setForm] = useState({ hook: script.hook, body: script.body, payoff: script.payoff });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setForm({ hook: script.hook, body: script.body, payoff: script.payoff }), [script]);
  const words = `${form.hook} ${form.body} ${form.payoff}`.trim().split(/\s+/).filter(Boolean).length;
  const dirty = form.hook !== script.hook || form.body !== script.body || form.payoff !== script.payoff;

  const save = async () => {
    setSaving(true);
    setErr(null);
    try {
      await put(`/scripts/${script.id}`, form);
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="text-xs font-semibold uppercase tracking-wider text-zinc-500">Script {version}</div>
      {(["hook", "body", "payoff"] as const).map((k) => (
        <label key={k} className="block">
          <span className="text-xs uppercase tracking-wide text-zinc-500">{k}</span>
          <textarea className="input mt-1" rows={k === "body" ? 5 : 3} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
        </label>
      ))}
      {script.alt_hook && <p className="text-xs text-zinc-500">Alternative hook: {script.alt_hook}</p>}
      <div className="flex items-center justify-between text-xs text-zinc-500">
        <span className={words > 25 ? "text-amber-300" : ""}>{words} words · ~{(words / 2.5).toFixed(1)}s</span>
        <button className="btn-primary" disabled={!dirty || saving} onClick={save}>Save as new version</button>
      </div>
      {err && <p className="text-sm text-red-300">{err}</p>}
    </div>
  );
}
