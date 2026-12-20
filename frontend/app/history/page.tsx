"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import { Experiment, api } from "@/lib/api";

export default function HistoryPage() {
  const [rows, setRows] = useState<Experiment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [passwordRequired, setPasswordRequired] = useState(true);
  const [target, setTarget] = useState<Experiment | null>(null);

  useEffect(() => {
    api.experiments().then(setRows).catch((e) => setError(e.message));
    api.health().then((h) => setPasswordRequired(h.run_password_required)).catch(() => {});
  }, []);

  return (
    <div className="card">
      <div className="px-5 py-4 border-b border-line">
        <h1 className="text-xl font-semibold">Experiment history</h1>
      </div>
      {error && <p className="p-5 text-sm">{error}</p>}
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase tracking-wider text-ink-2">
          <tr>
            <th className="px-5 py-2 font-medium">Race</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium text-right">Agents</th>
            <th className="px-3 py-2 font-medium text-right">Reached target</th>
            <th className="px-3 py-2 font-medium text-right">Created</th>
            <th className="px-5 py-2"><span className="sr-only">Actions</span></th>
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
              <td className="px-3 py-2.5 text-right text-ink-2 tabular-nums">{new Date(e.created_at + (e.created_at.endsWith("Z") ? "" : "Z")).toLocaleString()}</td>
              <td className="px-5 py-2.5 text-right">
                <button
                  className="text-ink-2 underline hover:text-ink disabled:opacity-40 disabled:no-underline"
                  onClick={() => setTarget(e)}
                  disabled={e.status === "running"}
                  title={e.status === "running" ? "Cancel the race before deleting it" : undefined}
                  aria-label={`Delete ${e.challenge.start} → ${e.challenge.target}`}
                >
                  Delete
                </button>
              </td>
            </tr>
          ))}
          {rows?.length === 0 && (
            <tr><td colSpan={6} className="px-5 py-8 text-center text-ink-2">No experiments yet.</td></tr>
          )}
        </tbody>
      </table>
      {target && (
        <DeleteDialog
          experiment={target}
          passwordRequired={passwordRequired}
          onClose={() => setTarget(null)}
          onDeleted={(id) => {
            setRows((rs) => rs?.filter((r) => r.id !== id) ?? rs);
            setTarget(null);
          }}
        />
      )}
    </div>
  );
}

/** Asks for the run password every time: deleting can't be undone, so a saved password isn't enough. */
function DeleteDialog({ experiment, passwordRequired, onClose, onDeleted }: {
  experiment: Experiment;
  passwordRequired: boolean;
  onClose: () => void;
  onDeleted: (id: string) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const race = `${experiment.challenge.start} → ${experiment.challenge.target}`;

  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    if (passwordRequired && !password) return;
    setBusy(true);
    setMsg(null);
    try {
      await api.remove(experiment.id, passwordRequired ? password : undefined);
      onDeleted(experiment.id);
    } catch (err) {
      const m = (err as Error).message;
      setMsg(/password/i.test(m) || m === "Unauthorized" ? "Wrong run password." : m);
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && !busy && ref.current?.close()}
      aria-labelledby="delete-title"
      className="card m-auto w-[min(26rem,calc(100vw-2rem))] p-0 backdrop:bg-black/30"
    >
      <form onSubmit={submit} className="space-y-4 p-5">
        <div className="space-y-1.5">
          <h2 id="delete-title" className="text-base font-semibold">Delete this experiment?</h2>
          <p className="text-sm text-ink-2">
            <span className="font-medium text-ink">{race}</span> will be removed for good: its runs, events,
            analysis and screenshots. This can&apos;t be undone.
          </p>
        </div>
        {passwordRequired && (
          <div className="space-y-1.5">
            <label htmlFor="delete-password" className="block text-sm text-ink-2">Run password</label>
            <input
              id="delete-password"
              type="password"
              autoFocus
              autoComplete="current-password"
              value={password}
              onChange={(e) => { setPassword(e.target.value); setMsg(null); }}
              className="w-full rounded-md border border-line bg-plane px-2 py-1"
            />
          </div>
        )}
        {msg && <p role="alert" className="text-xs" style={{ color: "var(--critical)" }}>✕ {msg}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => ref.current?.close()} disabled={busy}
            className="rounded-md border border-line px-3 py-1 text-sm hover:bg-plane disabled:opacity-40">
            Cancel
          </button>
          <button type="submit" disabled={busy || (passwordRequired && !password)}
            className="rounded-md px-3 py-1 text-sm font-medium text-white disabled:opacity-40"
            style={{ background: "var(--critical)" }}>
            {busy ? "Deleting…" : "Delete"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
