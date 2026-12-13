import { useOnline } from "../lib/offline/status";
import { Notice } from "./ui";

const OLD_MS = 10 * 60_000;

/** "Saved on this phone, last updated ..." under a page's title when what it shows may be old: there is no signal, the refresh
 *  failed, or it is more than 10 minutes old and still being asked for again. */
export function SavedNote({ query }: { query: { data?: unknown; dataUpdatedAt: number; isError?: boolean; isFetching?: boolean } }) {
  const online = useOnline();
  const { data, dataUpdatedAt, isError, isFetching } = query;
  const refreshing = !!isFetching && Date.now() - dataUpdatedAt > OLD_MS;
  if (data === undefined || !dataUpdatedAt || (online && !isError && !refreshing)) return null;
  const when = new Date(query.dataUpdatedAt).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  return <p role="status" data-testid="saved-note" className="mb-3 text-xs font-medium text-amber-900">Saved on this phone, last updated {when}</p>;
}

export const QUEUED_TEXT = "Saved on this phone. It will be sent when you have a signal.";

/** Shown after a form was kept on the phone (no signal). It is never worded as saved on the server. */
export function QueuedNote({ show }: { show: boolean }) {
  return <div role="status" data-testid="queued-note">{show && <Notice tone="info" title={QUEUED_TEXT}>You can see it under Waiting at the top of the page.</Notice>}</div>;
}

/** One short line near edit controls: they are switched off while there is no signal. */
export function WriteHint() {
  const online = useOnline();
  if (online) return null;
  return <p data-testid="needs-signal" className="text-xs font-semibold text-amber-900">Needs a signal: changes to saved records are switched off until you reconnect.</p>;
}

/** For features that need the internet (AI): says so while offline, and the feature must not give any result. */
export function NeedsSignal({ what }: { what?: string }) {
  const online = useOnline();
  if (online) return null;
  return <Notice tone="warn" title="This needs a signal.">{what ? `${what} needs the internet. ` : ""}Connect to the internet and try again.</Notice>;
}
