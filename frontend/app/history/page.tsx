"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Experiment, api, runPassword } from "@/lib/api";

export default function HistoryPage() {
  const [rows, setRows] = useState<Experiment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Deleting needs the run password, so the action only shows where it can work.
  const [canDelete, setCanDelete] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);

  useEffect(() => {
    api.experiments().then(setRows).catch((e) => setError(e.message));
    api.health()
      .then((h) => setCanDelete(!h.run_password_required || Boolean(runPassword.get())))
      .catch(() => {});
  }, []);

  async function remove(e: Experiment) {
    const race = `${e.challenge.start} → ${e.challenge.target}`;
    if (!window.confirm(`Delete "${race}"?\n\nIts runs, events, analysis and screenshots are removed for good.`)) return;
    setDeleting(e.id);
    setError(null);
    try {
      await api.remove(e.id);
      setRows((rs) => rs?.filter((r) => r.id !== e.id) ?? rs);
    } catch (err) {
      setError(`Could not delete "${race}": ${(err as Error).message}`);
    } finally {
      setDeleting(null);
    }
  }

  const cols = canDelete ? 6 : 5;
  return (
    <div className="card">
      <div className="px-5 py-4 border-b border-line">
        <h1 className="text-xl font-semibold">Experiment history</h1>
      </div>
      {error && <p className="px-5 py-3 text-sm border-b border-line" role="alert">{error}</p>}
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase tracking-wider text-ink-2">
          <tr>
            <th className="px-5 py-2 font-medium">Race</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium text-right">Agents</th>
            <th className="px-3 py-2 font-medium text-right">Reached target</th>
            <th className={`${canDelete ? "px-3" : "px-5"} py-2 font-medium text-right`}>Created</th>
            {canDelete && <th className="px-5 py-2"><span className="sr-only">Actions</span></th>}
          </tr>
        </thead>
        <tbody>
          {rows?.map((e) => (
            <tr key={e.id} className="border-t border-line hover:bg-plane">
              <td className="px-5 py-2.5">
                <Link href={`/experiments/${e.id}`} className="font-medium hover:underline">
                  {e.challenge.start} → {e.challenge.target}
                </Link>
              </td>
              <td className="px-3 py-2.5 text-ink-2">{e.status}</td>
              <td className="px-3 py-2.5 text-right tabular-nums">{e.run_count}</td>
              <td className="px-3 py-2.5 text-right tabular-nums">{e.success_count}</td>
              <td className={`${canDelete ? "px-3" : "px-5"} py-2.5 text-right text-ink-2 tabular-nums`}>{new Date(e.created_at + (e.created_at.endsWith("Z") ? "" : "Z")).toLocaleString()}</td>
              {canDelete && (
                <td className="px-5 py-2.5 text-right">
                  <button
                    className="text-ink-2 underline hover:text-ink disabled:opacity-40 disabled:no-underline"
                    onClick={() => remove(e)}
                    disabled={deleting !== null || e.status === "running"}
                    title={e.status === "running" ? "Cancel the race before deleting it" : undefined}
                    aria-label={`Delete ${e.challenge.start} → ${e.challenge.target}`}
                  >
                    {deleting === e.id ? "Deleting…" : "Delete"}
                  </button>
                </td>
              )}
            </tr>
          ))}
          {rows?.length === 0 && (
            <tr><td colSpan={cols} className="px-5 py-8 text-center text-ink-2">No experiments yet.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
