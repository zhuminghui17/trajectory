"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Preset, api, runPassword } from "@/lib/api";

const TRACK_INFO: Record<string, string> = {
  decision: "Chooses from a structured list of the page's valid links",
  browser: "Uses browser structure and browser tools",
  vision: "Sees screenshots only and acts with mouse and keyboard",
};

interface Selected {
  key: number;
  preset: Preset;
  seed?: number;
}

export default function SetupPage() {
  const router = useRouter();
  const [presets, setPresets] = useState<Preset[]>([]);
  const [start, setStart] = useState("Honey bee");
  const [target, setTarget] = useState("Flower");
  const [selected, setSelected] = useState<Selected[]>([]);
  const [maxActions, setMaxActions] = useState(30);
  const [timeLimit, setTimeLimit] = useState(180);
  const [maxCost, setMaxCost] = useState<string>("");
  const [concurrency, setConcurrency] = useState(4);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recent, setRecent] = useState<{ start: string; target: string }[]>([]);

  useEffect(() => {
    api.agents().then((d) => {
      setPresets(d.presets);
      // Default lineup: every model agent that has a key configured, plus one random baseline as the control.
      const random = d.presets.find((p) => p.id === "random");
      const models = d.presets.filter((p) => p.available && p.id !== "random");
      const lineup: Selected[] = models.map((p, i) => ({ key: i + 1, preset: p }));
      if (random) lineup.push({ key: 100, preset: random, seed: 1 });
      setSelected(lineup);
    }).catch((e) => setError(`Backend unreachable: ${e.message}`));
    api.challenges().then((c) => setRecent(c.slice(0, 6))).catch(() => {});
  }, []);

  const add = (p: Preset) => setSelected((s) => [...s, { key: Date.now(), preset: p, seed: p.id === "random" ? s.length + 1 : undefined }]);
  const remove = (key: number) => setSelected((s) => s.filter((x) => x.key !== key));
  const tracks = new Set(selected.map((s) => s.preset.track));

  async function loadDaily() {
    setBusy(true);
    setError(null);
    try {
      const d = await api.daily();
      setStart(d.start);
      setTarget(d.target);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function launch() {
    setBusy(true);
    setError(null);
    try {
      const exp = await api.create({
        start, target,
        agents: selected.map((s) => ({ preset_id: s.preset.id, config: s.seed != null ? { seed: s.seed } : {} })),
        max_actions: maxActions, time_limit_s: timeLimit, concurrency,
        max_cost_usd: maxCost ? Number(maxCost) : null,
      });
      router.push(`/experiments/${exp.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="grid lg:grid-cols-[1fr_380px] gap-6">
      <div className="space-y-6">
        <section className="card p-6">
          <h1 className="text-2xl font-semibold tracking-tight">New experiment</h1>
          <p className="text-sm text-ink-2 mt-1">
            Every agent plays the same race in its own isolated browser on Luke&apos;s Wiki Race, clicking real links.
          </p>
          <div className="grid sm:grid-cols-[1fr_auto_1fr] gap-3 items-end mt-6">
            <label className="block">
              <span className="text-xs uppercase tracking-wider text-ink-2">Start page</span>
              <input value={start} onChange={(e) => setStart(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-plane px-3 py-2 text-[15px]" />
            </label>
            <span className="text-ink-2 pb-2 text-center">→</span>
            <label className="block">
              <span className="text-xs uppercase tracking-wider text-ink-2">Target page</span>
              <input value={target} onChange={(e) => setTarget(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-plane px-3 py-2 text-[15px]" />
            </label>
          </div>
          <div className="flex flex-wrap gap-2 mt-3 text-xs">
            <button onClick={loadDaily} disabled={busy} className="px-2.5 py-1 rounded-full border border-line hover:bg-plane">
              Use today&apos;s race
            </button>
            {recent.map((c) => (
              <button key={c.start + c.target} onClick={() => { setStart(c.start); setTarget(c.target); }}
                className="px-2.5 py-1 rounded-full border border-line text-ink-2 hover:bg-plane">
                {c.start} → {c.target}
              </button>
            ))}
          </div>
          <p className="text-[11px] text-ink-2 mt-2">Titles are resolved to canonical Wikipedia titles, because the game only counts an exact match on the target.</p>
        </section>

        <section className="card p-6">
          <h2 className="font-semibold">Agents</h2>
          <div className="mt-3 grid sm:grid-cols-2 gap-2">
            {presets.map((p) => (
              <button key={p.id} onClick={() => p.available && add(p)} disabled={!p.available}
                className="text-left rounded-lg border border-line px-3 py-2 hover:bg-plane disabled:opacity-45 disabled:cursor-not-allowed">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">{p.label}</span>
                  <span className="text-[10px] uppercase tracking-wider text-ink-2">{p.track}</span>
                </div>
                <div className="text-[11px] text-ink-2 mt-0.5">
                  {p.available ? TRACK_INFO[p.track] : `Needs ${p.requires?.replace("+", " + ")} configured`}
                </div>
              </button>
            ))}
          </div>
        </section>
      </div>

      <aside className="space-y-4">
        <section className="card p-5">
          <h2 className="font-semibold">Lineup ({selected.length})</h2>
          <ul className="mt-3 space-y-1.5">
            {selected.map((s, i) => (
              <li key={s.key} className="flex items-center gap-2 text-sm">
                <span className="w-2.5 h-2.5 rounded-full" style={{ background: `var(--series-${(i % 8) + 1})` }} />
                <span className="flex-1 truncate">{s.preset.label}{s.seed != null ? ` · seed ${s.seed}` : ""}</span>
                <button onClick={() => remove(s.key)} className="text-ink-2 hover:text-ink text-xs" aria-label="Remove">✕</button>
              </li>
            ))}
            {!selected.length && <li className="text-sm text-ink-2">Pick agents from the list.</li>}
          </ul>
          {tracks.size > 1 && (
            <p className="mt-3 text-[11px] rounded-md bg-plane p-2 text-ink-2">
              Mixed tracks ({[...tracks].join(", ")}). This is an <b>exploratory cross-track</b> comparison, not a controlled one.
            </p>
          )}
        </section>
        <section className="card p-5 space-y-3 text-sm">
          <h2 className="font-semibold">Budgets</h2>
          <Num label="Max actions per agent" value={maxActions} set={setMaxActions} min={1} max={500} />
          <Num label="Time limit (s)" value={timeLimit} set={setTimeLimit} min={10} max={3600} />
          <Num label="Concurrent browsers" value={concurrency} set={setConcurrency} min={1} max={16} />
          <label className="flex items-center justify-between gap-3">
            <span className="text-ink-2">Max cost per agent (USD)</span>
            <input value={maxCost} onChange={(e) => setMaxCost(e.target.value)} placeholder="none"
              className="w-24 rounded-md border border-line bg-plane px-2 py-1 text-right tabular-nums" />
          </label>
          <p className="text-[11px] text-ink-2">The game itself also ends a run after 49 clicks.</p>
        </section>
        <RunPasswordField />
        {error && <p className="text-sm" style={{ color: "var(--critical)" }}>✕ {error}</p>}
        <button onClick={launch} disabled={busy || !selected.length || !start || !target}
          className="w-full rounded-lg py-3 font-medium bg-ink text-surface disabled:opacity-40">
          {busy ? "Starting…" : "Start experiment"}
        </button>
      </aside>
    </div>
  );
}

/** Shown when the server requires a run password. Viewing results never needs it. */
function RunPasswordField() {
  const [required, setRequired] = useState(false);
  const [saved, setSaved] = useState(false);
  const [value, setValue] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api.health().then((h) => setRequired(h.run_password_required)).catch(() => {});
    setSaved(Boolean(runPassword.get()));
  }, []);
  if (!required) return null;

  const save = async () => {
    setMsg(null);
    try {
      await api.checkPassword(value);
      runPassword.set(value);
      setSaved(true);
      setValue("");
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  if (saved) {
    return (
      <p className="flex items-center justify-between text-xs text-ink-2">
        <span>✓ Run password saved in this browser</span>
        <button className="underline hover:text-ink" onClick={() => { runPassword.clear(); setSaved(false); }}>Forget</button>
      </p>
    );
  }
  return (
    <section className="space-y-1.5">
      <label className="block text-sm text-ink-2" htmlFor="run-password">Run password (needed to start experiments)</label>
      <div className="flex gap-2">
        <input id="run-password" type="password" value={value} onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && value && save()} autoComplete="current-password"
          className="min-w-0 flex-1 rounded-md border border-line bg-plane px-2 py-1" />
        <button onClick={save} disabled={!value} className="rounded-md border border-line px-3 py-1 text-sm hover:bg-plane disabled:opacity-40">Unlock</button>
      </div>
      {msg && <p className="text-xs" style={{ color: "var(--critical)" }}>✕ {msg}</p>}
    </section>
  );
}

function Num({ label, value, set, min, max }: { label: string; value: number; set: (n: number) => void; min: number; max: number }) {
  return (
    <label className="flex items-center justify-between gap-3">
      <span className="text-ink-2">{label}</span>
      <input type="number" value={value} min={min} max={max} onChange={(e) => set(Number(e.target.value))}
        className="w-24 rounded-md border border-line bg-plane px-2 py-1 text-right tabular-nums" />
    </label>
  );
}
