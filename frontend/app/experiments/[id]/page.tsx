"use client";

import { use, useEffect, useMemo, useState } from "react";
import { AgentRun, NavEvent, api, media } from "@/lib/api";
import { STATUS_STYLE, agentColor, fmtMs } from "@/lib/colors";
import { useExperiment } from "@/lib/useExperiment";
import { LatencyChart, SemanticChart, SpeedEfficiencyChart } from "@/visualizations/Charts";
import TrajectoryGraph, { AgentMeta } from "@/visualizations/TrajectoryGraph";
import ComparisonTable from "@/components/ComparisonTable";
import PairTable from "@/components/PairTable";
import Timeline from "@/components/Timeline";

const parseTs = (s: string | null) => (s ? Date.parse(s.endsWith("Z") || s.includes("+") ? s : `${s}Z`) : null);

export default function ExperimentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { experiment, events, analysis, error, connected, livePaths, setAnalysis } = useExperiment(id);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [focus, setFocus] = useState<string | null>(null);
  const [timelineRun, setTimelineRun] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());

  const running = experiment?.status === "running";
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, [running]);

  const agents: AgentMeta[] = useMemo(
    () => (experiment?.runs ?? []).map((r) => ({ id: r.id, label: r.label, color: agentColor(r.position) })),
    [experiment?.runs],
  );

  if (error) return <p className="text-sm">Could not load experiment: {error}</p>;
  if (!experiment) return <p className="text-sm text-ink-2">Loading…</p>;

  const started = parseTs(experiment.started_at);
  const finished = parseTs(experiment.finished_at);
  const elapsed = started ? ((finished ?? now) - started) / 1000 : 0;
  const ch = experiment.challenge;
  const crossTrack = experiment.params.comparison === "cross_track_exploratory";

  const toggle = (rid: string) =>
    setHidden((h) => {
      const n = new Set(h);
      if (n.has(rid)) n.delete(rid);
      else n.add(rid);
      return n;
    });

  return (
    <div className="space-y-5">
      {/* Header */}
      <section className="card p-5 flex flex-wrap items-center gap-x-8 gap-y-3">
        <div className="min-w-0">
          <div className="text-xs uppercase tracking-wider text-ink-2">Wiki Race · {ch.source}</div>
          <h1 className="text-2xl font-semibold tracking-tight truncate">
            {ch.start} <span className="text-ink-2 font-normal">→</span> {ch.target}
          </h1>
        </div>
        <div className="flex items-center gap-6 ml-auto">
          <Stat label="Elapsed" value={`${elapsed.toFixed(1)} s`} />
          <Stat label="Reached target" value={`${experiment.runs.filter((r) => r.success).length}/${experiment.runs.length}`} />
          <Stat label="Status" value={experiment.status} />
          <span className="text-[11px] text-ink-2">{connected ? "● live" : "○ offline"}</span>
          {running && (
            <button onClick={() => api.cancel(id).catch((e) => alert(`Could not cancel: ${(e as Error).message}`))} className="rounded-lg border border-line px-3 py-1.5 text-sm hover:bg-plane">
              Cancel
            </button>
          )}
        </div>
        {crossTrack && (
          <p className="w-full text-[11px] text-ink-2">
            ⚠ Agents span several observation tracks ({(experiment.params.tracks ?? []).join(", ")}). Treat comparisons across tracks as exploratory, not controlled.
          </p>
        )}
      </section>

      {/* Agent panels */}
      <section className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" }}>
        {experiment.runs.map((r) => (
          <AgentPanel key={r.id} run={r} color={agentColor(r.position)} path={livePaths[r.id] ?? []} events={events}
            focused={focus === r.id} onFocus={() => setFocus(focus === r.id ? null : r.id)} />
        ))}
      </section>

      {/* Trajectory graph */}
      <section className="card overflow-hidden">
        <div className="px-5 py-3 border-b border-line flex flex-wrap items-center gap-3">
          <h2 className="font-semibold mr-2">Trajectory graph</h2>
          {agents.map((a) => (
            <button key={a.id} onClick={() => toggle(a.id)} onDoubleClick={() => setFocus(focus === a.id ? null : a.id)}
              className="flex items-center gap-1.5 text-xs px-2 py-1 rounded-full border border-line"
              style={{ opacity: hidden.has(a.id) ? 0.35 : 1, outline: focus === a.id ? `2px solid ${a.color}` : undefined }}
              title="Click to show or hide; double-click to highlight">
              <span className="w-2.5 h-2.5 rounded-full" style={{ background: a.color }} />
              {a.label}
            </button>
          ))}
          <span className="ml-auto text-[11px] text-ink-2">Dashed edges go back to a page already visited. ↺ counts revisits. Hover a page for visit order and latency.</span>
        </div>
        <TrajectoryGraph paths={livePaths} start={ch.start} target={ch.target} agents={agents} events={events} hidden={hidden} focus={focus} />
      </section>

      {/* Analysis */}
      {analysis ? (
        <>
          <div className="grid lg:grid-cols-2 gap-5">
            <Card title="Semantic convergence" note={`${analysis.semantic_note} Model: ${analysis.semantic_model ?? "n/a"}.`}>
              <SemanticChart analysis={analysis} agents={agents} hidden={hidden} />
            </Card>
            <Card title="Speed vs. observed path efficiency">
              <SpeedEfficiencyChart analysis={analysis} agents={agents} hidden={hidden} />
            </Card>
          </div>
          <Card title="Latency breakdown" note="Model inference is time spent waiting on model APIs. Browser execution is clicking and waiting for the game to load the page. Overhead is everything else in the run's wall-clock time.">
            <LatencyChart analysis={analysis} agents={agents} hidden={hidden} />
          </Card>
          <Card title="Agent comparison">
            <ComparisonTable analysis={analysis} agents={agents} runs={experiment.runs} />
          </Card>
          {analysis.pairs.length > 0 && (
            <Card title="Path similarity" note="Jaccard compares sets of pages; LCS compares order. Both are shown with and without the shared start and target pages.">
              <PairTable analysis={analysis} agents={agents} />
            </Card>
          )}
          <div className="flex justify-end">
            <button className="text-xs text-ink-2 hover:text-ink" onClick={() => api.analysis(id, true).then(setAnalysis).catch((e) => alert(`Could not recompute: ${(e as Error).message}`))}>
              Recompute analysis (picks up newer best observed paths)
            </button>
          </div>
        </>
      ) : (
        <div className="card p-5 text-sm text-ink-2">
          {running ? "Analysis runs once every agent has finished, so it never affects measured time." : "Computing analysis…"}
        </div>
      )}

      <Card title="Action timeline">
        <div className="flex flex-wrap gap-2 mb-3">
          {agents.map((a) => (
            <button key={a.id} onClick={() => setTimelineRun(a.id)}
              className="flex items-center gap-1.5 text-xs px-2 py-1 rounded-full border border-line"
              style={{ background: (timelineRun ?? agents[0]?.id) === a.id ? "var(--plane)" : undefined }}>
              <span className="w-2.5 h-2.5 rounded-full" style={{ background: a.color }} />
              {a.label}
            </button>
          ))}
        </div>
        <Timeline events={events.filter((e) => e.run_id === (timelineRun ?? agents[0]?.id))} />
      </Card>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wider text-ink-2">{label}</div>
      <div className="font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function Card({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="card p-5">
      <h2 className="font-semibold">{title}</h2>
      {note && <p className="text-[11px] text-ink-2 mt-0.5 mb-3">{note}</p>}
      {!note && <div className="mb-3" />}
      {children}
    </section>
  );
}

function AgentPanel({ run, color, path, events, focused, onFocus }: {
  run: AgentRun; color: string; path: string[]; events: NavEvent[]; focused: boolean; onFocus: () => void;
}) {
  const st = STATUS_STYLE[run.status] ?? STATUS_STYLE.pending;
  const runEvents = events.filter((e) => e.run_id === run.id);
  const actions = runEvents.filter((e) => e.kind === "action").length;
  const shot = [...runEvents].reverse().find((e) => e.screenshot)?.screenshot ?? run.last_screenshot;
  const last = [...runEvents].reverse().find((e) => e.kind === "action");
  return (
    <button onClick={onFocus} className="card text-left overflow-hidden" style={{ outline: focused ? `2px solid ${color}` : undefined }}>
      <div className="h-1" style={{ background: color }} />
      <div className="aspect-[16/10] bg-plane overflow-hidden border-b border-line">
        {shot ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={media(shot)!} alt={`Latest screenshot for ${run.label}`} className="w-full h-full object-cover object-top" />
        ) : (
          <div className="w-full h-full flex items-center justify-center text-xs text-ink-2">no screenshot yet</div>
        )}
      </div>
      <div className="p-3 space-y-1.5">
        <div className="flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: color }} />
          <span className="font-medium text-sm truncate">{run.label}</span>
          <span className="ml-auto text-[11px] shrink-0 flex items-center gap-1" style={{ color: st.color }}>
            <span aria-hidden>{st.icon}</span>
            <span className="text-ink">{st.label}</span>
          </span>
        </div>
        <div className="text-xs text-ink-2 truncate">on <span className="text-ink">{path[path.length - 1] ?? "—"}</span></div>
        <div className="flex gap-4 text-xs tabular-nums">
          <span><b>{Math.max(0, path.length - 1)}</b> <span className="text-ink-2">hops</span></span>
          <span><b>{actions}</b> <span className="text-ink-2">actions</span></span>
          <span className="text-ink-2 uppercase text-[10px] tracking-wider ml-auto self-center">{run.track}</span>
        </div>
        {last?.summary && <div className="text-[11px] text-ink-2 line-clamp-2">“{last.summary}”</div>}
        {run.error && <div className="text-[11px] line-clamp-2" style={{ color: "var(--critical)" }}>{run.error}</div>}
        {run.outcome_reason && run.status !== "completed" && !run.error && (
          <div className="text-[11px] text-ink-2">stopped: {run.outcome_reason}</div>
        )}
        {run.wall_time_ms != null && (
          <div className="text-[11px] text-ink-2">{fmtMs(run.wall_time_ms)} wall · {fmtMs(run.game_time_ms)} in-game{run.cost_usd != null ? ` · $${run.cost_usd.toFixed(4)}` : ""}</div>
        )}
      </div>
    </button>
  );
}

