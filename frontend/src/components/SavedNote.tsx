import { useOnline } from "../lib/offline/status";
import { Notice } from "./ui";

/** "Saved on this phone, last updated ..." under a page's title when it shows saved data because there is no signal. */
export function SavedNote({ query }: { query: { data?: unknown; dataUpdatedAt: number; isError?: boolean } }) {
  const online = useOnline();
  if (query.data === undefined || !query.dataUpdatedAt || (online && !query.isError)) return null;
  const when = new Date(query.dataUpdatedAt).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  return <p role="status" data-testid="saved-note" className="mb-3 text-xs font-medium text-amber-900">Saved on this phone, last updated {when}</p>;
}

/** For features that need the internet (AI): says so while offline, and the feature must not give any result. */
export function NeedsSignal({ what }: { what?: string }) {
  const online = useOnline();
  if (online) return null;
  return <Notice tone="warn" title="This needs a signal.">{what ? `${what} needs the internet. ` : ""}Connect to the internet and try again.</Notice>;
}
