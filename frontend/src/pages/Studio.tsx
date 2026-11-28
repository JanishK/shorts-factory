import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { post, put, useApi, type Run, type Video } from "../api";
import { Badge, Card, Empty, ErrorBox, NotConnected, PageHeader, ago } from "../components/ui";

interface Script {
  id: number; version: number; hook: string; alt_hook: string | null; body: string; payoff: string;
  voiceover_text: string; word_count: number; est_duration_s: number; is_current: boolean; edited_by_human: boolean;
}
interface Scene { id: number; order: number; start_s: number; end_s: number; narration_segment: string; visual_description: string; direction: Record<string, unknown>; render_status: string }
interface Detail {
  video: Video & { qc_report: Record<string, unknown>; titles: string[]; description: string | null; hashtags: string[] };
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
      <div className="mb-6 grid gap-3 md:grid-cols-3">
        <NotConnected what="Script generation" phase={2}>Scripts are written by the Scriptwriter agent. You can already edit any stored script; edits are saved as new versions.</NotConnected>
        <NotConnected what="Animation & scene regeneration" phase={3}>Storyboards, scene previews and per-scene regeneration arrive with the Animation Director and renderer.</NotConnected>
        <NotConnected what="Voiceover & render previews" phase={3}>Piper narration and final MP4 previews play here once the production agents are built.</NotConnected>
      </div>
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
  const d = useApi<Detail>(`/videos/${id}`);
  const [err, setErr] = useState<string | null>(null);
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

  return (
    <div className="space-y-6">
      <Card title={video.chosen_title ?? d.data.idea.title} right={<Badge>{video.status}</Badge>}>
        <div className="flex flex-wrap items-center gap-4 text-sm text-zinc-400">
          <span>QC score: <b className="text-zinc-100">{video.qc_score ?? "—"}</b></span>
          <span>Duration: <b className="text-zinc-100">{video.duration_s ? `${video.duration_s}s` : "—"}</b></span>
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

      <Card title={storyboard ? `Storyboard · ${storyboard.animation_style.replace(/_/g, " ")}` : "Storyboard"}>
        {storyboard ? (
          <ol className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {storyboard.scenes.map((s) => (
              <li key={s.id} className="rounded-lg border border-ink-700 bg-ink-850 p-3 text-sm">
                <div className="flex justify-between text-xs text-zinc-500"><span>Scene {s.order + 1}</span><span>{s.start_s}s – {s.end_s}s</span></div>
                <p className="mt-1 text-zinc-200">“{s.narration_segment}”</p>
                <p className="mt-1 text-zinc-400">{s.visual_description}</p>
                <div className="mt-2"><Badge>{s.render_status}</Badge></div>
              </li>
            ))}
          </ol>
        ) : <Empty title="No storyboard yet" />}
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Voiceover">
          {voiceover ? <p className="text-sm text-zinc-300">{voiceover.voice_personality} · {voiceover.duration_s ?? "—"}s</p> : <Empty title="No voiceover yet" />}
        </Card>
        <Card title="Final render">
          {video.file_path ? <p className="text-sm text-zinc-300">{video.file_path}</p> : <Empty title="Not rendered yet" />}
        </Card>
      </div>
    </div>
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
