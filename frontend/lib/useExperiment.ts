"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { API_BASE, Analysis, Experiment, NavEvent, api } from "./api";

/** Loads an experiment, its events and analysis, and keeps them live over SSE. */
export function useExperiment(id: string) {
  const [experiment, setExperiment] = useState<Experiment | null>(null);
  const [events, setEvents] = useState<NavEvent[]>([]);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const refetchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refetch = useCallback(async () => {
    try {
      const [e, ev] = await Promise.all([api.experiment(id), api.events(id)]);
      setExperiment(e);
      setEvents(ev);
      if (e.status !== "running" && e.status !== "created") {
        api.analysis(id).then(setAnalysis).catch(() => {});
      }
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  const scheduleRefetch = useCallback(() => {
    if (refetchTimer.current) return;
    refetchTimer.current = setTimeout(() => {
      refetchTimer.current = null;
      refetch();
    }, 700);
  }, [refetch]);

  useEffect(() => {
    refetch();
    const es = new EventSource(`${API_BASE}/api/experiments/${id}/stream`);
    es.addEventListener("open", () => setConnected(true));
    es.addEventListener("error", () => setConnected(false));
    es.addEventListener("event", (msg) => {
      const { event } = JSON.parse((msg as MessageEvent).data) as { event: NavEvent };
      setEvents((prev) => (prev.some((p) => p.run_id === event.run_id && p.seq === event.seq) ? prev : [...prev, event]));
      if (event.kind === "status" || event.kind === "transition") scheduleRefetch();
    });
    es.addEventListener("experiment", () => scheduleRefetch());
    es.addEventListener("analysis", () => api.analysis(id).then(setAnalysis).catch(() => {}));
    return () => es.close();
  }, [id, refetch, scheduleRefetch]);

  /** Live paths from transition events, so the graph grows before runs are persisted. */
  const livePaths = useMemo(() => {
    const paths: Record<string, string[]> = {};
    const sorted = [...events].filter((e) => e.kind === "transition").sort((a, b) => a.seq - b.seq);
    for (const e of sorted) {
      if (!e.destination_page) continue;
      (paths[e.run_id] ??= []).push(e.destination_page);
    }
    for (const r of experiment?.runs ?? []) {
      if (r.path && r.path.length >= (paths[r.id]?.length ?? 0)) paths[r.id] = r.path;
    }
    return paths;
  }, [events, experiment]);

  return { experiment, events, analysis, error, connected, livePaths, refetch, setAnalysis };
}
