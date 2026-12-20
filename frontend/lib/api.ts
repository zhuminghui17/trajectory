export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export type RunStatus = "pending" | "starting" | "running" | "completed" | "failed" | "timed_out" | "cancelled";

export interface AgentRun {
  id: string;
  experiment_id: string;
  position: number;
  label: string;
  architecture: string;
  track: "decision" | "browser" | "vision";
  config: Record<string, unknown>;
  model_versions: string[] | null;
  status: RunStatus;
  outcome_reason: string | null;
  success: boolean | null;
  path: string[] | null;
  error: string | null;
  wall_time_ms: number | null;
  game_time_ms: number | null;
  actions: number;
  transitions: number;
  inference_ms: number;
  browser_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  last_screenshot: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Experiment {
  id: string;
  name: string;
  status: "created" | "running" | "completed" | "cancelled" | "failed";
  params: Record<string, unknown> & { max_actions?: number; time_limit_s?: number; comparison?: string; tracks?: string[] };
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  challenge: { id: string; start: string; target: string; source: string };
  runs: AgentRun[];
  run_count?: number;
  success_count?: number;
}

export interface NavEvent {
  id?: number;
  experiment_id: string;
  run_id: string;
  seq: number;
  step_index: number;
  kind: "action" | "transition" | "status" | "error";
  timestamp: string;
  elapsed_ms: number | null;
  current_page: string | null;
  action: Record<string, unknown> | null;
  destination_page: string | null;
  candidate_count: number | null;
  inference_ms: number | null;
  browser_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  screenshot: string | null;
  result: string | null;
  error: string | null;
  summary: string | null;
  status: string | null;
}

export interface Preset {
  id: string;
  label: string;
  architecture: string;
  track: string;
  config: Record<string, unknown>;
  requires: string | null;
  available: boolean;
}

export interface RunAnalysis {
  run_id: string;
  label: string;
  track: string;
  architecture: string;
  status: string;
  success: boolean;
  outcome_reason: string | null;
  path: string[];
  game_time_ms: number | null;
  cost_usd: number | null;
  temporal: {
    completion_ms: number | null;
    inference_ms: number;
    browser_ms: number;
    overhead_ms: number | null;
    avg_decision_latency_ms: number | null;
    avg_navigation_latency_ms: number | null;
    time_per_hop_ms: number | null;
  };
  length: { transitions: number; unique_pages: number; actions: number };
  observed_efficiency: number | null;
  revisits: { revisit_count: number; revisit_rate: number; cycles: string[][]; repeated_edges: [string, string, number][] };
  semantic: {
    similarities: number[];
    deltas: number[];
    max_similarity: number | null;
    final_similarity: number | null;
    regressions: number;
    avg_progress_per_hop: number | null;
  } | null;
}

export interface PairAnalysis {
  a: string;
  b: string;
  all_pages: PairSim;
  excluding_endpoints: PairSim;
}
export interface PairSim {
  jaccard: number | null;
  lcs_normalized: number | null;
  shared_nodes: string[];
  shared_edges: [string, string][];
  divergence_page: string | null;
  divergence_index: number | null;
  convergence_pages: string[];
}

export interface Analysis {
  experiment_id: string;
  start: string;
  target: string;
  best_observed_path_length: number | null;
  efficiency_note: string;
  semantic_model: string | null;
  semantic_error: string | null;
  semantic_note: string;
  runs: Record<string, RunAnalysis>;
  pairs: PairAnalysis[];
}

// The run password lives only in this browser (localStorage) and is sent with every request as a header.
const PASSWORD_KEY = "trajectory.runPassword";
export const runPassword = {
  get: () => (typeof window === "undefined" ? null : window.localStorage.getItem(PASSWORD_KEY)),
  set: (v: string) => window.localStorage.setItem(PASSWORD_KEY, v),
  clear: () => window.localStorage.removeItem(PASSWORD_KEY),
};

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const pw = runPassword.get();
  const r = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(pw ? { "x-run-password": pw } : {}), ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const body = await r.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new Error(detail);
  }
  return r.json() as Promise<T>;
}

export const api = {
  health: () => req<{ ok: boolean; run_password_required: boolean }>("/api/health"),
  checkPassword: (pw: string) => req<{ ok: boolean }>("/api/auth/check", { method: "POST", headers: { "x-run-password": pw } }),
  agents: () => req<{ presets: Preset[] }>("/api/agents"),
  challenges: () => req<{ id: string; start: string; target: string; source: string }[]>("/api/challenges"),
  daily: () => req<{ id: string; start: string; target: string }>("/api/challenges/daily"),
  experiments: () => req<Experiment[]>("/api/experiments"),
  experiment: (id: string) => req<Experiment>(`/api/experiments/${id}`),
  events: (id: string) => req<NavEvent[]>(`/api/experiments/${id}/events`),
  analysis: (id: string, refresh = false) => req<Analysis>(`/api/experiments/${id}/analysis${refresh ? "?refresh=true" : ""}`),
  remove: (id: string, password?: string) =>
    req<{ deleted: string; screenshots_removed: boolean | null }>(`/api/experiments/${id}`, {
      method: "DELETE",
      ...(password ? { headers: { "x-run-password": password } } : {}),
    }),
  cancel: (id: string) => req<{ cancelled: boolean }>(`/api/experiments/${id}/cancel`, { method: "POST" }),
  create: (body: unknown) => req<Experiment>("/api/experiments", { method: "POST", body: JSON.stringify(body) }),
};

export const media = (p: string | null) => (p ? `${API_BASE}${p}` : null);
