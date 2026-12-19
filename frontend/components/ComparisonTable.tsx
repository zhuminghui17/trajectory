import type { AgentRun, Analysis } from "@/lib/api";
import { STATUS_STYLE, fmtMs, fmtPct } from "@/lib/colors";
import type { AgentMeta } from "@/visualizations/TrajectoryGraph";

/** Table view of every metric, so the charts' data is readable without relying on color. */
export default function ComparisonTable({ analysis, agents, runs }: { analysis: Analysis; agents: AgentMeta[]; runs: AgentRun[] }) {
  const cols = [
    "Agent", "Track", "Outcome", "Hops", "Unique", "Actions", "Efficiency", "Wall time", "In-game", "Avg decision",
    "Avg navigation", "Revisits", "Max sim.", "Regressions", "Tokens in/out", "Cost",
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs tabular-nums">
        <thead>
          <tr className="text-left text-ink-2">
            {cols.map((c) => <th key={c} className="px-2 py-1.5 font-medium whitespace-nowrap">{c}</th>)}
          </tr>
        </thead>
        <tbody>
          {agents.map((a) => {
            const r = analysis.runs[a.id];
            const run = runs.find((x) => x.id === a.id);
            if (!r || !run) return null;
            const st = STATUS_STYLE[r.status] ?? STATUS_STYLE.failed;
            return (
              <tr key={a.id} className="border-t border-line">
                <td className="px-2 py-2 whitespace-nowrap">
                  <span className="inline-block w-2.5 h-2.5 rounded-full mr-1.5 align-middle" style={{ background: a.color }} />
                  {a.label}
                  {run.model_versions?.length ? <div className="text-[10px] text-ink-2 ml-4">{run.model_versions.join(", ")}</div> : null}
                </td>
                <td className="px-2 py-2 text-ink-2">{r.track}</td>
                <td className="px-2 py-2 whitespace-nowrap"><span style={{ color: st.color }}>{st.icon}</span> {r.outcome_reason ?? r.status}</td>
                <td className="px-2 py-2">{r.length.transitions}</td>
                <td className="px-2 py-2">{r.length.unique_pages}</td>
                <td className="px-2 py-2">{r.length.actions}</td>
                <td className="px-2 py-2">{fmtPct(r.observed_efficiency)}</td>
                <td className="px-2 py-2 whitespace-nowrap">{fmtMs(r.temporal.completion_ms)}</td>
                <td className="px-2 py-2 whitespace-nowrap">{fmtMs(r.game_time_ms)}</td>
                <td className="px-2 py-2 whitespace-nowrap">{fmtMs(r.temporal.avg_decision_latency_ms)}</td>
                <td className="px-2 py-2 whitespace-nowrap">{fmtMs(r.temporal.avg_navigation_latency_ms)}</td>
                <td className="px-2 py-2">{r.revisits.revisit_count} ({fmtPct(r.revisits.revisit_rate)})</td>
                <td className="px-2 py-2">{r.semantic?.max_similarity?.toFixed(3) ?? "–"}</td>
                <td className="px-2 py-2">{r.semantic?.regressions ?? "–"}</td>
                <td className="px-2 py-2 whitespace-nowrap">{r.track === "decision" && r.architecture === "random" ? "–" : `${run.input_tokens}/${run.output_tokens}`}</td>
                <td className="px-2 py-2">{r.cost_usd != null ? `$${r.cost_usd.toFixed(4)}` : "–"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-[11px] text-ink-2 mt-2">
        Best observed path for this challenge: {analysis.best_observed_path_length ?? "none yet"} hops. Wall time is measured by Trajectory from the first observation. In-game time is the game&apos;s own clock, which leaves out page loads. Cost appears only when the provider reports it or prices are configured.
      </p>
    </div>
  );
}
