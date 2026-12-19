import type { NavEvent } from "./api";

export interface Visit {
  runId: string;
  order: number; // index in that agent's path
  latencyMs: number | null; // browser time of the click that led here
}

export interface GraphNode {
  id: string;
  title: string;
  visits: Visit[];
  runIds: string[];
  isStart: boolean;
  isTarget: boolean;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  runId: string;
  hop: number;
  count: number; // times this agent took this edge
  isBacktrack: boolean; // goes to a page this agent had already visited (revisit / cycle)
}

/** Merge several agents' paths into one directed multigraph keyed by page title. */
export function buildTrajectoryGraph(
  paths: Record<string, string[]>,
  start: string,
  target: string,
  events: NavEvent[] = [],
): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const nodes = new Map<string, GraphNode>();
  const edges = new Map<string, GraphEdge>();

  // browser latency of the click that produced each hop: last navigated action before hop i
  const hopLatency: Record<string, number[]> = {};
  for (const [runId] of Object.entries(paths)) {
    const evs = events.filter((e) => e.run_id === runId).sort((a, b) => a.seq - b.seq);
    const lat: number[] = [];
    let lastNav: number | null = null;
    for (const e of evs) {
      if (e.kind === "action" && e.browser_ms != null) lastNav = e.browser_ms;
      if (e.kind === "transition" && e.step_index > 0) lat[e.step_index] = lastNav ?? NaN;
    }
    hopLatency[runId] = lat;
  }

  const ensure = (title: string) => {
    let n = nodes.get(title);
    if (!n) {
      n = { id: title, title, visits: [], runIds: [], isStart: title === start, isTarget: title === target };
      nodes.set(title, n);
    }
    return n;
  };

  for (const [runId, path] of Object.entries(paths)) {
    const seen = new Set<string>();
    path.forEach((title, i) => {
      const n = ensure(title);
      const lat = hopLatency[runId]?.[i];
      n.visits.push({ runId, order: i, latencyMs: lat != null && !Number.isNaN(lat) ? lat : null });
      if (!n.runIds.includes(runId)) n.runIds.push(runId);
      if (i > 0) {
        const from = path[i - 1];
        const key = `${runId}|${from}|${title}`;
        const existing = edges.get(key);
        if (existing) existing.count += 1;
        else edges.set(key, { id: key, source: from, target: title, runId, hop: i, count: 1, isBacktrack: seen.has(title) });
      }
      seen.add(title);
    });
  }
  ensure(start).isStart = true;
  ensure(target).isTarget = true;
  return { nodes: [...nodes.values()], edges: [...edges.values()] };
}
