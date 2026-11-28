import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { patch, post, put, useApi, type Run, type Video } from "../api";
import { Badge, Card, Empty, ErrorBox, PageHeader, ago } from "../components/ui";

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

export default function Studio() {
  const videos = useApi<Video[]>("/videos", 15000);
  const [selected, setSelected] = useState<number | null>(null);
  useEffect(() => {
    if (selected === null && videos.data?.length) setSelected(videos.data[0].id);
  }, [videos.data, selected]);

  return (
    <>
      <PageHeader title="Video Studio" subtitle="Scripts, storyboards, voiceovers and renders for every video, traceable back to its research." />
      {videos.error && <ErrorBox error={videos.error} />}
      {videos.data && videos.data.length === 0 ? (
        <Card><Empty title="No videos produced yet">When a production run starts from an approved idea, its script, storyboard, voiceover and render show up here for review.</Empty></Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
          <Card title="Videos">
            <ul className="-m-2 space-y-1">
              {videos.data?.map((v) => (
                <li key={v.id}>
                  <button onClick={() => setSelected(v.id)} className={`w-full rounded-lg px-3 py-2 text-left ${selected === v.id ? "bg-ink-800 ring-1 ring-accent-violet/40" : "hover:bg-ink-850"}`}>
                    <div className="truncate text-sm text-zinc-100">{v.chosen_title ?? v.idea_title}</div>
                    <div className="mt-1 flex items-center gap-2 text-xs text-zinc-500"><Badge>{v.status}</Badge>{ago(v.created_at)}</div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          {selected !== null && <VideoDetail id={selected} onChange={videos.reload} />}
        </div>
      )}
    </>
  );
}

function VideoDetail({ id, onChange }: { id: number; onChange: () => void }) {
  const d = useApi<Detail>(`/videos/${id}`, 10000);
  const [err, setErr] = useState<string | null>(null);
  const [rerendering, setRerendering] = useState(false);
  if (d.error) return <ErrorBox error={d.error} />;
  if (!d.data) return null;
  const { video, research, scripts, storyboard, voiceover, runs } = d.data;
  const current = scripts.find((s) => s.is_current) ?? scripts[0];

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

  return (
    <div className="space-y-6">
      <Card title={video.chosen_title ?? d.data.idea.title} right={<Badge>{video.status}</Badge>}>
        <div className="flex flex-wrap items-center gap-4 text-sm text-zinc-400">
          <span>QC score: <b className="text-zinc-100">{video.qc_score ?? "—"}</b></span>
          <span>Duration: <b className="text-zinc-100">{video.duration_s ? `${video.duration_s.toFixed(1)}s` : "—"}</b></span>
          <span>Style: <b className="text-zinc-100">{video.animation_style ?? "—"}</b></span>
          {video.status === "awaiting_approval" && (
            <div className="ml-auto flex gap-2">
              <button className="btn-primary" onClick={() => decide("approved")}>Approve for publishing</button>
              <button className="btn-danger" onClick={() => decide("rejected")}>Reject</button>
            </div>
          )}
        </div>
        {err && <p className="mt-2 text-sm text-red-300">{err}</p>}
        {runs.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            {runs.map((r) => <Link key={r.id} to={`/runs/${r.id}`} className="text-accent-violet hover:underline">Pipeline run #{r.id} ({r.status.replace(/_/g, " ")})</Link>)}
          </div>
        )}
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title={current ? `Script v${current.version}${current.edited_by_human ? " (edited)" : ""}` : "Script"}>
          {current ? <ScriptEditor script={current} onSaved={d.reload} /> : <Empty title="No script yet" />}
        </Card>
        <Card title="Research record">
          {research ? (
            <div className="space-y-3 text-sm">
              <p className="text-zinc-300">{research.summary}</p>
              <ul className="list-disc space-y-1 pl-5 text-zinc-400">{research.verified_facts.map((f, i) => <li key={i}>{f.claim}</li>)}</ul>
              {research.flags.length > 0 && <div className="flex flex-wrap gap-1">{research.flags.map((f) => <Badge key={f} tone="amber">{f}</Badge>)}</div>}
              <ul className="space-y-1">{research.sources.map((s) => <li key={s.id} className="truncate"><a href={s.url} target="_blank" rel="noreferrer" className="text-accent-blue hover:underline">{s.title ?? s.url}</a> <Badge tone="zinc">{s.reliability}</Badge></li>)}</ul>
            </div>
          ) : <Empty title="No research record attached" />}
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-[22rem_1fr]">
        <Card title="Final render" right={video.file_path && !busy ? <button className="btn-ghost" disabled={rerendering} onClick={rerender}>{editedScenes ? "Re-render changed scenes" : "Re-render"}</button> : busy ? <Badge>running</Badge> : undefined}>
          {video.file_path ? (
            <video key={`${video.file_path}-${video.qc_score}-${runs.length}`} controls playsInline preload="metadata"
              poster={video.thumbnail_path ? `/api/videos/${id}/cover?r=${runs.length}` : undefined}
              src={`/api/videos/${id}/file?r=${runs.length}`} className="mx-auto aspect-[9/16] w-full max-w-[20rem] rounded-lg bg-black" />
          ) : <Empty title="Not rendered yet">The video appears here after the Video Production stage.</Empty>}
          {voiceover && <p className="mt-3 text-xs text-zinc-500">Voice: {voiceover.voice_personality.replace(/_/g, " ")} · {voiceover.duration_s?.toFixed(1) ?? "—"}s</p>}
        </Card>
        <QcCard report={video.qc_report} assets={video.assets ?? []} />
      </div>

      {video.titles?.length > 0 && <MetadataCard video={video} onSaved={d.reload} />}
      {d.data.publishing.length > 0 && (
        <Card title="Publishing">
          <ul className="space-y-2 text-sm">
            {d.data.publishing.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2">
                <Badge>{p.status}</Badge><Badge tone="zinc">{p.visibility}</Badge>
                {p.url && <a href={p.url} target="_blank" rel="noreferrer" className="text-accent-blue hover:underline">{p.url}</a>}
                {p.scheduled_for && <span className="text-zinc-400">goes live {new Date(p.scheduled_for).toLocaleString()}</span>}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title={storyboard ? `Storyboard · ${storyboard.animation_style.replace(/_/g, " ")}` : "Storyboard"}>
        {storyboard ? (
          <ol className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {storyboard.scenes.map((s) => <SceneCard key={s.id} scene={s} onSaved={d.reload} />)}
          </ol>
        ) : <Empty title="No storyboard yet" />}
        {editedScenes && <p className="mt-3 text-xs text-amber-300">Scene changes are saved. Press “Re-render changed scenes” to apply them; unchanged scenes are reused.</p>}
      </Card>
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
    <Card title="Title, description and tags" right={locked ? <span className="text-xs text-zinc-500">Uploaded: edit in YouTube Studio</span> : undefined}>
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
    </Card>
  );
}

function QcCard({ report, assets }: { report: QcReport; assets: Asset[] }) {
  if (!report.checks) return <Card title="Quality control"><Empty title="Not checked yet">Quality Control scores the render out of 100 after it is produced.</Empty></Card>;
  return (
    <Card title="Quality control" right={<Badge tone={(report.score ?? 0) >= (report.threshold ?? 85) ? "green" : "red"}>{`${report.score}/100`}</Badge>}>
      <ul className="space-y-1.5 text-sm">
        {report.checks.map((c) => (
          <li key={c.key} className="flex gap-2">
            <span className={c.passed ? "text-emerald-400" : "text-red-400"}>{c.passed ? "✓" : "✗"}</span>
            <span className="flex-1"><span className="text-zinc-200">{c.label}</span> <span className="text-zinc-500">· {c.detail}</span></span>
            <span className="text-xs text-zinc-500">{c.weight}</span>
          </li>
        ))}
      </ul>
      {report.not_checked && report.not_checked.length > 0 && (
        <p className="mt-3 text-xs text-zinc-500">Not checked automatically: {report.not_checked.join("; ")}.</p>
      )}
      {assets.length > 0 && (
        <div className="mt-4">
          <div className="mb-1 text-xs font-medium uppercase tracking-wide text-zinc-500">Assets and licences</div>
          <ul className="space-y-1 text-xs text-zinc-400">
            {assets.map((a, i) => <li key={i}><b className="text-zinc-300">{a.kind}</b>: {a.license}{a.attribution ? ` (credit: ${a.attribution})` : ""}</li>)}
          </ul>
        </div>
      )}
    </Card>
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
    <li className="rounded-lg border border-ink-700 bg-ink-850 p-3 text-sm">
      <div className="flex justify-between text-xs text-zinc-500"><span>Scene {scene.order + 1}</span><span>{scene.start_s.toFixed(1)}s – {scene.end_s.toFixed(1)}s</span></div>
      <p className="mt-1 text-zinc-200">“{scene.narration_segment}”</p>
      {!editing ? (
        <>
          <p className="mt-2 text-zinc-400">On screen: <b className="text-zinc-200">{dir.number ? `${dir.number} · ` : ""}{dir.emphasis || "—"}</b></p>
          <div className="mt-2 flex flex-wrap gap-1">
            {[dir.template, dir.icon, dir.camera, dir.transition].filter(Boolean).map((x) => <Badge key={x} tone="zinc">{x!}</Badge>)}
            <Badge>{scene.render_status}</Badge>
          </div>
          <button className="mt-2 text-xs text-accent-violet hover:underline" onClick={() => setEditing(true)}>Edit scene</button>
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

function ScriptEditor({ script, onSaved }: { script: Script; onSaved: () => void }) {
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
    <div className="space-y-3">
      {(["hook", "body", "payoff"] as const).map((k) => (
        <label key={k} className="block">
          <span className="text-xs uppercase tracking-wide text-zinc-500">{k}</span>
          <textarea className="input mt-1" rows={k === "body" ? 3 : 2} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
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
