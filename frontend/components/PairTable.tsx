import type { Analysis } from "@/lib/api";
import { fmtPct } from "@/lib/colors";
import type { AgentMeta } from "@/visualizations/TrajectoryGraph";

export default function PairTable({ analysis, agents }: { analysis: Analysis; agents: AgentMeta[] }) {
  const meta = Object.fromEntries(agents.map((a) => [a.id, a]));
  const Dot = ({ id }: { id: string }) => (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className="w-2.5 h-2.5 rounded-full" style={{ background: meta[id]?.color }} />
      {meta[id]?.label}
    </span>
  );
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs tabular-nums">
        <thead>
          <tr className="text-left text-ink-2">
            {["Pair", "Jaccard", "Jaccard (no endpoints)", "LCS", "LCS (no endpoints)", "Shared edges", "Diverge after", "Converge at"].map((c) => (
              <th key={c} className="px-2 py-1.5 font-medium whitespace-nowrap">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {analysis.pairs.map((p) => (
            <tr key={p.a + p.b} className="border-t border-line">
              <td className="px-2 py-2"><Dot id={p.a} /> <span className="text-ink-2">vs</span> <Dot id={p.b} /></td>
              <td className="px-2 py-2">{fmtPct(p.all_pages.jaccard)}</td>
              <td className="px-2 py-2">{fmtPct(p.excluding_endpoints.jaccard)}</td>
              <td className="px-2 py-2">{fmtPct(p.all_pages.lcs_normalized)}</td>
              <td className="px-2 py-2">{fmtPct(p.excluding_endpoints.lcs_normalized)}</td>
              <td className="px-2 py-2">{p.all_pages.shared_edges.length}</td>
              <td className="px-2 py-2">{p.all_pages.divergence_page ?? "–"}</td>
              <td className="px-2 py-2">{p.all_pages.convergence_pages.join(", ") || "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
