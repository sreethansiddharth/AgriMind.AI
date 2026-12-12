import { WifiOff } from "lucide-react";
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { useOnline } from "../lib/offline/status";

/** Task 4 and 5 set this to true once entries can be made offline and sent later; the longer promise is not shown before then. */
const ENTRIES_CAN_WAIT = false;

const LOOK_ONLY = "You are offline. You can look at saved information.";
const WITH_ENTRIES = "You are offline. You can look at saved information and make the entries listed under Waiting. Changes are saved on this phone and sent when you reconnect.";

/**
 * A slim bar at the top of the signed-in screens, only while the phone cannot reach the server.
 * Extension point (Task 5): pass `extra` (or fill the `data-slot="offline-waiting"` area) with the waiting count and a "Send now" button.
 */
export default function OfflineBar({ extra }: { extra?: ReactNode }) {
  const online = useOnline();
  const ref = useRef<HTMLDivElement>(null);
  // The sticky header and side menu sit below the bar: tell them how tall it is.
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (online || !ref.current) { root.style.removeProperty("--offline-bar-h"); return; }
    const set = () => root.style.setProperty("--offline-bar-h", `${ref.current?.offsetHeight ?? 0}px`);
    set();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(set) : null;
    ro?.observe(ref.current);
    return () => { ro?.disconnect(); root.style.removeProperty("--offline-bar-h"); };
  }, [online]);
  // The live region is always in the page and only its content changes, so screen readers announce "You are offline".
  return (
    <div role="status" aria-live="polite" data-testid="offline-region" className="sticky top-0 z-30">
      {!online && (
        <div ref={ref} data-testid="offline-bar"
          className="flex flex-wrap items-center gap-x-3 gap-y-1 bg-amber-100 px-3 py-2 text-sm leading-snug text-amber-950 shadow-sm ring-1 ring-amber-300">
          <WifiOff className="h-4 w-4 shrink-0" aria-hidden />
          <p className="min-w-0 flex-1 basis-60">{ENTRIES_CAN_WAIT ? WITH_ENTRIES : LOOK_ONLY}</p>
          <div data-slot="offline-waiting" className="flex items-center gap-2">{extra}</div>
        </div>
      )}
    </div>
  );
}
