import type { NavEvent } from "@/lib/api";
import { media } from "@/lib/api";
import { fmtMs } from "@/lib/colors";

function describe(e: NavEvent): string {
  if (e.kind === "transition") return e.step_index === 0 ? `Start on ${e.destination_page}` : `${e.current_page} → ${e.destination_page}`;
  if (e.kind === "status") return `Status: ${e.status}${e.result ? ` (${e.result})` : ""}`;
  if (e.kind === "error") return `Error: ${e.error}`;
  const a = e.action ?? {};
  if (a.type === "click_link" || a.type === "select_link") return `${a.type === "click_link" ? "Click" : "Choose"} “${a.link}”`;
  if (a.type === "browser_use_step") return "Browser Use step";
  const coord = Array.isArray(a.coordinate) ? ` @ ${(a.coordinate as number[]).join(",")}` : "";
  return `${String(a.action ?? a.type ?? "action")}${coord}${a.text ? ` “${a.text}”` : ""}`;
}

/** Chronological replay: browser actions and the page transitions they produced, kept separate. */
export default function Timeline({ events }: { events: NavEvent[] }) {
  const sorted = [...events].sort((a, b) => a.seq - b.seq);
  if (!sorted.length) return <p className="text-sm text-ink-2">No events yet.</p>;
  return (
    <ol className="max-h-[420px] overflow-y-auto text-xs divide-y divide-[var(--border)]">
      {sorted.map((e) => (
        <li key={`${e.run_id}-${e.seq}`} className="py-1.5 grid grid-cols-[64px_84px_1fr_auto] gap-3 items-start">
          <span className="text-ink-2 tabular-nums">{e.elapsed_ms != null ? `${(e.elapsed_ms / 1000).toFixed(2)}s` : ""}</span>
          <span className={`uppercase tracking-wider text-[10px] ${e.kind === "transition" ? "font-semibold" : "text-ink-2"}`}>
            {e.kind === "transition" ? `hop ${e.step_index}` : e.kind === "action" ? `action ${e.step_index}` : e.kind}
          </span>
          <span className="min-w-0">
            <span className={e.kind === "transition" ? "font-medium" : ""}>{describe(e)}</span>
            {e.summary && <span className="block text-ink-2 truncate">{e.summary}</span>}
            {e.error && e.kind !== "error" && <span className="block" style={{ color: "var(--critical)" }}>{e.error}</span>}
          </span>
          <span className="text-ink-2 tabular-nums text-right whitespace-nowrap">
            {e.candidate_count != null && <>{e.candidate_count} links · </>}
            {e.inference_ms ? <>model {fmtMs(e.inference_ms)} · </> : null}
            {e.browser_ms ? <>{e.kind === "transition" && e.step_index === 0 ? "setup" : "browser"} {fmtMs(e.browser_ms)}</> : null}
            {e.screenshot && (
              <a href={media(e.screenshot)!} target="_blank" rel="noreferrer" className="ml-2 underline">shot</a>
            )}
          </span>
        </li>
      ))}
    </ol>
  );
}
