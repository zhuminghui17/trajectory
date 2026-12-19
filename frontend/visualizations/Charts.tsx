"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import type { Analysis } from "@/lib/api";
import { fmtMs, fmtPct } from "@/lib/colors";
import type { AgentMeta } from "./TrajectoryGraph";

const axis = { stroke: "var(--axis)", tick: { fill: "var(--ink-2)", fontSize: 11 }, tickLine: false };
const tooltipStyle = {
  contentStyle: { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12, color: "var(--ink)" },
  labelStyle: { color: "var(--ink-2)" },
};

interface ChartProps {
  analysis: Analysis;
  agents: AgentMeta[];
  hidden: Set<string>;
}

/** B. Semantic similarity to the target at each hop, one line per agent. */
export function SemanticChart({ analysis, agents, hidden }: ChartProps) {
  const shown = agents.filter((a) => !hidden.has(a.id) && analysis.runs[a.id]?.semantic);
  const maxLen = Math.max(0, ...shown.map((a) => analysis.runs[a.id].semantic!.similarities.length));
  const rows = Array.from({ length: maxLen }, (_, hop) => {
    const row: Record<string, number | string | null> = { hop };
    for (const a of shown) {
      const r = analysis.runs[a.id];
      row[a.id] = r.semantic!.similarities[hop] ?? null;
      row[`${a.id}__page`] = r.path[hop] ?? null;
    }
    return row;
  });
  if (analysis.semantic_error) return <Empty text={`Semantic analysis unavailable: ${analysis.semantic_error}`} />;
  if (!shown.length) return <Empty text="No paths to analyze yet." />;
  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 18, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey="hop" {...axis} label={{ value: "hop", position: "insideBottom", offset: -8, fill: "var(--ink-2)", fontSize: 11 }} />
        <YAxis {...axis} domain={[-0.2, 1]} ticks={[-0.2, 0, 0.2, 0.4, 0.6, 0.8, 1]} tickFormatter={(v) => v.toFixed(1)} width={36} />
        <Tooltip
          {...tooltipStyle}
          labelFormatter={(h) => `Hop ${h}`}
          formatter={(v, key, item) => {
            const id = String(key);
            const page = (item?.payload as Record<string, string>)[`${id}__page`];
            return [`${Number(v).toFixed(3)}  ·  ${page}`, agents.find((a) => a.id === id)?.label ?? id];
          }}
        />
        {shown.map((a) => (
          <Line key={a.id} dataKey={a.id} stroke={a.color} strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: a.color }}
            activeDot={{ r: 5, stroke: "var(--surface)", strokeWidth: 2 }} connectNulls={false} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

/** C. Stacked time breakdown: model inference vs browser execution vs other overhead. */
export function LatencyChart({ analysis, agents, hidden }: ChartProps) {
  const rows = agents
    .filter((a) => !hidden.has(a.id) && analysis.runs[a.id]?.temporal.completion_ms != null)
    .map((a) => {
      const t = analysis.runs[a.id].temporal;
      return { id: a.id, label: a.label, inference: t.inference_ms / 1000, browser: t.browser_ms / 1000, overhead: (t.overhead_ms ?? 0) / 1000 };
    });
  if (!rows.length) return <Empty text="No completed timing data yet." />;
  return (
    <ResponsiveContainer width="100%" height={Math.max(160, rows.length * 44 + 70)}>
      <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }} barCategoryGap={10}>
        <CartesianGrid stroke="var(--grid)" horizontal={false} />
        <XAxis type="number" {...axis} tickFormatter={(v) => `${v}s`} />
        <YAxis type="category" dataKey="label" {...axis} width={150} />
        <Tooltip {...tooltipStyle} cursor={{ fill: "var(--grid)", opacity: 0.4 }} formatter={(v, k) => [`${Number(v).toFixed(2)} s`, String(k)]} />
        <Legend wrapperStyle={{ fontSize: 12, color: "var(--ink-2)" }} />
        <Bar dataKey="inference" name="Model inference" stackId="t" fill="var(--series-7)" stroke="var(--surface)" strokeWidth={2} isAnimationActive={false} />
        <Bar dataKey="browser" name="Browser execution" stackId="t" fill="var(--series-4)" stroke="var(--surface)" strokeWidth={2} isAnimationActive={false} />
        <Bar dataKey="overhead" name="Other overhead" stackId="t" fill="var(--axis)" stroke="var(--surface)" strokeWidth={2} radius={[0, 4, 4, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** D. Completion time vs observed path efficiency (successful runs only); failures listed separately. */
export function SpeedEfficiencyChart({ analysis, agents, hidden }: ChartProps) {
  const shown = agents.filter((a) => !hidden.has(a.id));
  const ok = shown.filter((a) => analysis.runs[a.id]?.success && analysis.runs[a.id].observed_efficiency != null);
  const failed = shown.filter((a) => analysis.runs[a.id] && !analysis.runs[a.id].success);
  return (
    <div>
      {ok.length ? (
        <ResponsiveContainer width="100%" height={260}>
          <ScatterChart margin={{ top: 8, right: 16, bottom: 18, left: 0 }}>
            <CartesianGrid stroke="var(--grid)" />
            <XAxis type="number" dataKey="time" name="Completion time" unit="s" {...axis}
              label={{ value: "completion time (s)", position: "insideBottom", offset: -8, fill: "var(--ink-2)", fontSize: 11 }} />
            <YAxis type="number" dataKey="eff" name="Observed efficiency" domain={[0, 1.08]} ticks={[0, 0.25, 0.5, 0.75, 1]} {...axis} tickFormatter={fmtPct} width={44} />
            <ZAxis type="number" dataKey="hops" range={[80, 400]} name="Hops" />
            <Tooltip {...tooltipStyle} cursor={{ strokeDasharray: "3 3" }}
              content={({ payload }) => {
                const p = payload?.[0]?.payload as { label: string; time: number; eff: number; hops: number } | undefined;
                return p ? (
                  <div className="card p-2 text-xs">
                    <div className="font-semibold">{p.label}</div>
                    <div>{p.time.toFixed(1)} s · {p.hops} hops · efficiency {fmtPct(p.eff)}</div>
                  </div>
                ) : null;
              }} />
            {ok.map((a) => {
              const r = analysis.runs[a.id];
              return (
                <Scatter key={a.id} name={a.label} fill={a.color} stroke="var(--surface)" strokeWidth={2} isAnimationActive={false}
                  data={[{ label: a.label, time: (r.temporal.completion_ms ?? 0) / 1000, eff: r.observed_efficiency, hops: r.length.transitions }]} />
              );
            })}
          </ScatterChart>
        </ResponsiveContainer>
      ) : (
        <Empty text="No successful runs yet. Efficiency is only computed for runs that reached the target." />
      )}
      {failed.length > 0 && (
        <div className="mt-2 text-xs text-ink-2">
          <span className="font-medium text-ink">Not plotted (did not reach target): </span>
          {failed.map((a, i) => (
            <span key={a.id}>
              {i > 0 && ", "}
              <span className="inline-block w-2 h-2 rounded-full mr-1 align-middle" style={{ background: a.color }} />
              {a.label} ({analysis.runs[a.id].outcome_reason ?? "failed"}, {fmtMs(analysis.runs[a.id].temporal.completion_ms)})
            </span>
          ))}
        </div>
      )}
      <p className="mt-2 text-[11px] text-ink-2">{analysis.efficiency_note} Point size shows hops.</p>
    </div>
  );
}

export function Empty({ text }: { text: string }) {
  return <div className="h-40 flex items-center justify-center text-sm text-ink-2 text-center px-6">{text}</div>;
}
