"use client";

import "@xyflow/react/dist/style.css";
import ELK from "elkjs/lib/elk.bundled.js";
import {
  Background,
  BaseEdge,
  Controls,
  Edge,
  EdgeProps,
  Handle,
  MarkerType,
  Node,
  NodeProps,
  Position,
  ReactFlow,
  ReactFlowProvider,
  getBezierPath,
  useReactFlow,
} from "@xyflow/react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import type { NavEvent } from "@/lib/api";
import { fmtMs } from "@/lib/colors";
import { GraphNode, buildTrajectoryGraph } from "@/lib/graph";

const elk = new ELK();

export interface AgentMeta {
  id: string;
  label: string;
  color: string;
}

interface Props {
  paths: Record<string, string[]>;
  start: string;
  target: string;
  agents: AgentMeta[];
  events?: NavEvent[];
  hidden: Set<string>;
  focus: string | null;
  height?: number;
}

type PageData = GraphNode & { agents: AgentMeta[]; dim: boolean; focus: string | null } & Record<string, unknown>;

const NODE_H = 40;
const nodeWidth = (t: string, agentCount = 1) =>
  Math.min(260, Math.max(96, t.length * 7.2 + 30 + Math.min(4, agentCount) * 8));

const PageNode = memo(function PageNode({ data }: NodeProps<Node<PageData>>) {
  const [hover, setHover] = useState(false);
  const byAgent = data.agents.filter((a) => data.runIds.includes(a.id));
  const revisits = data.visits.length - data.runIds.length;
  const ring = data.isTarget ? "3px solid var(--good)" : data.isStart ? "3px solid var(--ink)" : "1px solid var(--axis)";
  return (
    <div
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{ width: nodeWidth(data.title, data.runIds.length), height: NODE_H, border: ring, opacity: data.dim ? 0.18 : 1, background: "var(--surface)" }}
      className="relative rounded-lg px-2 flex items-center gap-1.5 text-[12px] leading-tight shadow-sm"
    >
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      <div className="flex -space-x-1 shrink-0">
        {byAgent.slice(0, 4).map((a) => (
          <span key={a.id} className="w-2.5 h-2.5 rounded-full" style={{ background: a.color, boxShadow: "0 0 0 2px var(--surface)" }} />
        ))}
      </div>
      <span className="truncate font-medium">{data.title}</span>
      {revisits > 0 && (
        <span className="ml-auto shrink-0 text-[10px] px-1 rounded bg-plane text-ink-2" title="revisits">
          ↺{revisits}
        </span>
      )}
      {(data.isStart || data.isTarget) && (
        <span className="absolute -top-2.5 left-2 text-[9px] uppercase tracking-wider px-1 rounded bg-surface text-ink-2 border border-line">
          {data.isTarget ? "target" : "start"}
        </span>
      )}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
      {hover && (
        <div className="absolute z-50 top-full mt-2 left-0 w-64 card p-3 text-[11px] shadow-lg pointer-events-none">
          <div className="font-semibold text-[12px] mb-1">{data.title}</div>
          <div className="text-ink-2 mb-2">
            {data.runIds.length} agent{data.runIds.length === 1 ? "" : "s"} · {data.visits.length} visit{data.visits.length === 1 ? "" : "s"}
          </div>
          {data.visits.map((v, i) => {
            const a = data.agents.find((x) => x.id === v.runId);
            return (
              <div key={i} className="flex items-center gap-2 py-0.5">
                <span className="w-2 h-2 rounded-full" style={{ background: a?.color }} />
                <span className="truncate flex-1">{a?.label}</span>
                <span className="text-ink-2 tabular-nums">hop {v.order}</span>
                <span className="text-ink-2 tabular-nums w-14 text-right">{v.order === 0 ? "" : fmtMs(v.latencyMs)}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
});

type FlowEdgeData = { color: string; offset: number; dashed: boolean; dim: boolean; count: number; hop: number; label: string };

function OffsetEdge({ id, sourceX, sourceY, targetX, targetY, data, markerEnd }: EdgeProps<Edge<FlowEdgeData>>) {
  const o = data?.offset ?? 0;
  const [path, lx, ly] = getBezierPath({
    sourceX, sourceY: sourceY + o, targetX, targetY: targetY + o,
    sourcePosition: Position.Right, targetPosition: Position.Left,
  });
  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        style={{
          stroke: data?.color, strokeWidth: 2, opacity: data?.dim ? 0.1 : 0.9,
          strokeDasharray: data?.dashed ? "5 4" : undefined,
        }}
      />
      {data && data.count > 1 && !data.dim && (
        <text x={lx} y={ly + o - 4} fontSize={10} textAnchor="middle" fill="var(--ink-2)">×{data.count}</text>
      )}
      <title>{`${data?.label} · hop ${data?.hop}${data?.dashed ? " · revisit" : ""}`}</title>
    </>
  );
}

const nodeTypes = { page: PageNode };
const edgeTypes = { offset: OffsetEdge };

function GraphInner({ paths, start, target, agents, events = [], hidden, focus, height = 560 }: Props) {
  const [nodes, setNodes] = useState<Node<PageData>[]>([]);
  const [edges, setEdges] = useState<Edge<FlowEdgeData>[]>([]);
  const { fitView, setViewport } = useReactFlow();
  const frame = useRef<HTMLDivElement>(null);

  const visiblePaths = useMemo(
    () => Object.fromEntries(Object.entries(paths).filter(([id]) => !hidden.has(id))),
    [paths, hidden],
  );
  const graph = useMemo(() => buildTrajectoryGraph(visiblePaths, start, target, events), [visiblePaths, start, target, events]);
  const layoutKey = useMemo(
    () => graph.nodes.map((n) => n.id).sort().join("|") + "#" + [...new Set(graph.edges.map((e) => `${e.source}>${e.target}`))].sort().join("|"),
    [graph],
  );
  const agentById = useMemo(() => Object.fromEntries(agents.map((a) => [a.id, a])), [agents]);

  useEffect(() => {
    let cancelled = false;
    // Only forward moves shape the layout. A revisit (dashed) goes back to a page the agent
    // already saw; letting it into the layout would bend the normal paths backwards.
    // Edges into the start or out of the target can only be revisits too.
    const pairs = new Map<string, { source: string; target: string }>();
    graph.edges.forEach((e) => {
      if (e.isBacktrack || e.source === e.target) return;
      const s = graph.nodes.find((n) => n.id === e.source);
      const t = graph.nodes.find((n) => n.id === e.target);
      if (t?.isStart || s?.isTarget) return;
      pairs.set(`${e.source}>${e.target}`, { source: e.source, target: e.target });
    });
    // Input order = the earliest hop at which any agent reached the page, then agent order.
    // It seeds crossing minimization so each agent's path tends to keep its own row.
    const agentIdx = Object.fromEntries(agents.map((a, i) => [a.id, i]));
    const firstHop = (n: GraphNode) => Math.min(...n.visits.map((v) => v.order));
    const firstAgent = (n: GraphNode) => Math.min(...n.runIds.map((r) => agentIdx[r] ?? 99));
    const ordered = [...graph.nodes].sort((a, b) => firstHop(a) - firstHop(b) || firstAgent(a) - firstAgent(b));
    elk
      .layout({
        id: "root",
        layoutOptions: {
          "elk.algorithm": "layered",
          "elk.direction": "RIGHT",
          "elk.layered.spacing.nodeNodeBetweenLayers": "56",
          "elk.spacing.nodeNode": "24",
          "elk.layered.spacing.edgeNodeBetweenLayers": "16",
          // Only edges in a real cycle (two agents walking between the same pages in opposite
          // directions) are flipped; every other step points right.
          "elk.layered.cycleBreaking.strategy": "GREEDY",
          // Columns follow hops: a page sits as far left as its shortest route from the start allows.
          "elk.layered.layering.strategy": "LONGEST_PATH_SOURCE",
          "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
          "elk.layered.crossingMinimization.greedySwitch.type": "TWO_SIDED",
          "elk.layered.thoroughness": "60",
          "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
          "elk.separateConnectedComponents": "false",
        },
        children: ordered.map((n) => ({
          id: n.id,
          width: nodeWidth(n.title, n.runIds.length),
          height: NODE_H,
          // The start is always the leftmost column and the target the rightmost.
          ...(n.isStart || n.isTarget
            ? { layoutOptions: { "elk.layered.layering.layerConstraint": n.isStart ? "FIRST_SEPARATE" : "LAST_SEPARATE" } }
            : {}),
        })),
        edges: [...pairs.entries()].map(([k, p]) => ({ id: k, sources: [p.source], targets: [p.target] })),
      })
      .then((res) => {
        if (cancelled) return;
        const pos = Object.fromEntries((res.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]));
        setNodes(
          graph.nodes.map((n) => ({
            id: n.id,
            type: "page",
            position: pos[n.id] ?? { x: 0, y: 0 },
            data: { ...n, agents, dim: !!focus && !n.runIds.includes(focus) && !n.isTarget && !n.isStart, focus },
          })),
        );
        const groups = new Map<string, string[]>();
        graph.edges.forEach((e) => {
          const k = `${e.source}>${e.target}`;
          const g = groups.get(k) ?? [];
          if (!g.includes(e.runId)) g.push(e.runId);
          groups.set(k, g);
        });
        setEdges(
          graph.edges.map((e) => {
            const g = groups.get(`${e.source}>${e.target}`)!;
            const k = g.indexOf(e.runId);
            const color = agentById[e.runId]?.color ?? "var(--ink-2)";
            return {
              id: e.id,
              source: e.source,
              target: e.target,
              type: "offset",
              markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
              data: {
                color, offset: (k - (g.length - 1) / 2) * 5, dashed: e.isBacktrack, dim: !!focus && focus !== e.runId,
                count: e.count, hop: e.hop, label: agentById[e.runId]?.label ?? "",
              },
            };
          }),
        );
        // Fit the whole graph when it stays readable. A long race opens at the start, readable,
        // and is panned to the right.
        requestAnimationFrame(() => {
          const w = frame.current?.clientWidth ?? 1000;
          const kids = res.children ?? [];
          const gw = Math.max(1, ...kids.map((c) => (c.x ?? 0) + (c.width ?? 0)));
          const gh = Math.max(1, ...kids.map((c) => (c.y ?? 0) + (c.height ?? 0)));
          const fit = Math.min(1, (w - 48) / gw, (height - 48) / gh);
          if (fit >= 0.55) fitView({ padding: 0.08, duration: 300, maxZoom: 1 });
          else {
            const z = Math.max(0.55, Math.min(0.8, (height - 48) / gh));
            const s0 = pos[start] ?? { x: 0, y: 0 };
            const y = Math.min(24, height / 2 - (s0.y + NODE_H / 2) * z);
            setViewport({ x: -s0.x * z + 24, y, zoom: z }, { duration: 300 });
          }
        });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layoutKey, focus, agents]);

  return (
    <div ref={frame} style={{ height }} className="w-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        nodesDraggable
        nodesConnectable={false}
        elementsSelectable={false}
        minZoom={0.1}
        zoomOnScroll={false}
        preventScrolling={false}
        zoomOnPinch
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={24} size={1} color="var(--grid)" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}

export default function TrajectoryGraph(props: Props) {
  return (
    <ReactFlowProvider>
      <GraphInner {...props} />
    </ReactFlowProvider>
  );
}
