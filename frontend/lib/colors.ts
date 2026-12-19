/** Categorical agent colors: fixed order by agent position, never cycled, never re-ranked. */
export const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`);

export function agentColor(position: number): string {
  return position < SERIES.length ? SERIES[position] : "var(--ink-2)"; // a 9th+ agent folds to neutral
}

export const STATUS_STYLE: Record<string, { color: string; icon: string; label: string }> = {
  pending: { color: "var(--ink-2)", icon: "○", label: "Pending" },
  starting: { color: "var(--ink-2)", icon: "◌", label: "Starting" },
  running: { color: "var(--series-1)", icon: "▶", label: "Running" },
  completed: { color: "var(--good)", icon: "✓", label: "Reached target" },
  failed: { color: "var(--critical)", icon: "✕", label: "Failed" },
  timed_out: { color: "var(--serious)", icon: "⏱", label: "Timed out" },
  cancelled: { color: "var(--warning)", icon: "■", label: "Cancelled" },
};

export const fmtMs = (ms: number | null | undefined) =>
  ms == null ? "–" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;

export const fmtPct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
