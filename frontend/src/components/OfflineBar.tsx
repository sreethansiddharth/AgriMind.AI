import { ChevronDown, ChevronUp, CloudUpload, WifiOff } from "lucide-react";
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { discard, useQueue, type QueueItem } from "../lib/offline/queue";
import { useOnline } from "../lib/offline/status";
import { confirmToast } from "../lib/toast";

const OFFLINE_TEXT = "Offline: saved information only. New entries wait to be sent.";

async function confirmDiscard(i: QueueItem) {
  const partly = i.kind === "plant_case" && !!i.caseId;
  if (await confirmToast({
    title: `Discard "${i.label}"?`,
    description: partly ? "The rest of it is removed from this phone, photos included. The case already on the server stays there."
      : "It has not been sent. It is removed from this phone for good.",
    confirmLabel: "Discard", cancelLabel: "Keep it", danger: true,
  })) await discard(i.id);
}

const when = (t: number) => new Date(t).toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

function stateText(i: QueueItem): string {
  if (i.status === "rejected") return `Not accepted: ${i.error || "the server did not accept it."}`;
  if (i.status === "sending") return "Sending now";
  if (i.retryAt && i.retryAt > Date.now()) return "Waiting to send. It will be tried again soon.";
  return "Waiting to send";
}

/**
 * A slim bar at the top of the signed-in screens: offline it says so; whenever entries wait on the phone (also online) it shows how
 * many, a "Send now" button and a list that can be opened, with a discard button for each entry.
 */
export default function OfflineBar({ extra }: { extra?: ReactNode }) {
  const online = useOnline();
  const { items, waiting, rejected, count, sendNow } = useQueue();
  const [open, setOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const listId = useId();
  const shown = !online || count > 0;
  // The sticky header and side menu sit below the bar: tell them how tall it is.
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (!shown || !wrap.current) { root.style.removeProperty("--offline-bar-h"); return; }
    const set = () => root.style.setProperty("--offline-bar-h", `${wrap.current?.offsetHeight ?? 0}px`);
    set();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(set) : null;
    ro?.observe(wrap.current);
    return () => { ro?.disconnect(); root.style.removeProperty("--offline-bar-h"); };
  }, [shown]);

  const countText = [waiting > 0 && `${waiting} waiting to send`, rejected > 0 && `${rejected} not accepted`].filter(Boolean).join(", ");
  const send = async () => { setSending(true); try { await sendNow(); } finally { setSending(false); } };
  const tone = online ? "bg-sky-50 text-sky-950 ring-sky-200" : "bg-amber-100 text-amber-950 ring-amber-300";

  // The live regions are always in the page and only their content changes, so screen readers announce "You are offline" and the count.
  return (
    <div ref={wrap} className="sticky top-0 z-30">
      <div role="status" aria-live="polite" data-testid="offline-region">
        {!online && (
          <div data-testid="offline-bar"
            className="flex items-center gap-x-1.5 bg-amber-100 px-2 py-1 text-xs leading-4 text-amber-950 shadow-sm ring-1 ring-amber-300 sm:px-3 sm:text-sm">
            <WifiOff className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <p className="min-w-0 flex-1">{OFFLINE_TEXT}</p>
            {extra && <div data-slot="offline-waiting" className="flex items-center gap-2">{extra}</div>}
          </div>
        )}
      </div>
      <div role="status" aria-live="polite" data-testid="waiting-count" className="sr-only">{countText}</div>
      {count > 0 && (
        <div data-testid="waiting-bar" className={`flex flex-wrap items-center gap-x-2 gap-y-1 px-3 py-1 text-sm shadow-sm ring-1 ${tone}`}>
          <CloudUpload className="h-4 w-4 shrink-0" aria-hidden />
          <p className="min-w-0 flex-1 basis-24 font-semibold leading-5" data-testid="waiting-text" aria-hidden>{countText}</p>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={() => void send()} disabled={sending} aria-label="Send now"
              className="min-h-[44px] rounded-lg bg-leaf-600 px-3 text-sm font-semibold text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-700 focus-visible:ring-offset-2 disabled:opacity-60">
              {sending ? "Sending…" : "Send now"}
            </button>
            <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls={listId}
              className="inline-flex min-h-[44px] items-center gap-1 rounded-lg border border-current bg-white/70 px-3 text-sm font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-700 focus-visible:ring-offset-2">
              {open ? "Hide list" : "Show list"}{open ? <ChevronUp className="h-4 w-4" aria-hidden /> : <ChevronDown className="h-4 w-4" aria-hidden />}
            </button>
          </div>
        </div>
      )}
      {count > 0 && open && (
        <ul id={listId} data-testid="waiting-list" aria-label="Entries waiting to be sent"
          className="max-h-[50vh] divide-y divide-gray-200 overflow-y-auto bg-white px-3 text-sm shadow-md ring-1 ring-gray-200">
          {items.map((i) => (
            <li key={i.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2">
              <div className="min-w-0 flex-1 basis-48">
                <p className="break-words font-medium text-gray-900">{i.label}</p>
                <p className="text-xs text-gray-600">Made {when(i.createdAt)}</p>
                <p className={`break-words text-xs ${i.status === "rejected" ? "font-semibold text-red-800" : "text-gray-700"}`}>{stateText(i)}</p>
              </div>
              <button type="button" onClick={() => void confirmDiscard(i)} disabled={i.status === "sending"} aria-label={`Discard: ${i.label}`}
                className="min-h-[44px] rounded-lg border border-red-300 px-3 text-sm font-semibold text-red-800 hover:bg-red-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600 disabled:opacity-50">
                Discard
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
