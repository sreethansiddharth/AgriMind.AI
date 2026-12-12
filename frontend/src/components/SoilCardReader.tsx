import { Camera } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { ApiError, api, errorMessage } from "../lib/api";
import { Button, Notice } from "./ui";

export type CardResult = {
  is_soil_card: boolean;
  values: Record<string, number>;
  flags: Record<string, string>;
  sample_date: string | null;
  lab_name: string | null;
  soil_texture: string | null;
};

// Starts with the prefix of lib/kept.ts, which signing out clears, so the notice comes back for the next person.
const NOTICE_KEY = "am_kept:soilcard_notice_seen";
const seen = () => { try { return sessionStorage.getItem(NOTICE_KEY) === "1"; } catch { return false; } };
const markSeen = () => { try { sessionStorage.setItem(NOTICE_KEY, "1"); } catch { /* blocked: asked again next time */ } };

export const NO_VALUES_MESSAGE = "No values could be read. Take a straight, well-lit photo of the whole card, or type them.";

// Reads a photographed soil health card. Nothing is saved: the page puts the numbers in the form for the farmer to check.
export default function SoilCardReader({ farmId, onRead, onStart, resetKey }: {
  farmId: string; onRead: (result: CardResult) => void | { filled: number; typing: number };
  /** Called when a photo is sent, so the page can tell what the farmer changes while waiting. */
  onStart?: () => void;
  /** A change here throws away a read in progress (for example after Save). */
  resetKey?: number;
}) {
  const inputId = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const summaryRef = useRef<HTMLDivElement>(null);
  const [message, setMessage] = useState<{ tone: "error" | "info"; text: string } | null>(null);
  // Each read gets a number. Cancelling, changing farm or leaving the page moves the counter on, so a late answer is ignored.
  const current = useRef(0);
  // The page's newest handler, not the one from when the photo was chosen.
  const onReadRef = useRef(onRead); onReadRef.current = onRead;
  const onStartRef = useRef(onStart); onStartRef.current = onStart;

  useEffect(() => {
    current.current += 1;
    setBusy(false);
    setMessage(null);
    setAsking(false);
    setSummary(null);
    return () => { current.current += 1; };
  }, [farmId, resetKey]);

  useEffect(() => { if (summary) summaryRef.current?.focus(); }, [summary]);

  const choose = () => {
    setMessage(null);
    if (seen()) fileRef.current?.click();
    else setAsking(true);
  };

  const read = async (file: File) => {
    const mine = ++current.current;
    setBusy(true);
    setMessage(null);
    setSummary(null);
    onStartRef.current?.();
    try {
      const form = new FormData();
      form.append("farm_id", farmId);
      form.append("photo", file);
      // Nothing is saved by a read, so no "saved" toast; problems are shown next to the button instead.
      const out: CardResult = await api("/soil-tests/read-card", { form, toast: false });
      if (mine !== current.current) return;
      if (!out.is_soil_card || (Object.keys(out.values ?? {}).length === 0 && Object.keys(out.flags ?? {}).length === 0)) {
        setMessage({ tone: "info", text: NO_VALUES_MESSAGE });
      } else {
        const counts = onReadRef.current(out);
        const filled = counts ? counts.filled : Object.keys(out.values ?? {}).length;
        const typing = counts ? counts.typing : Object.keys(out.flags ?? {}).filter((k) => out.values?.[k] === undefined).length;
        setSummary(`${filled} value${filled === 1 ? "" : "s"} filled from the photo, check each one against your card; ${typing} need${typing === 1 ? "s" : ""} typing.`);
      }
    } catch (e) {
      if (mine !== current.current) return;
      setMessage({ tone: "error", text: e instanceof ApiError && e.status === 429 ? "You have read 10 cards in the last hour. Please type the values or try again later." : errorMessage(e) });
    } finally {
      if (mine === current.current) setBusy(false);
    }
  };

  const cancel = () => {
    current.current += 1;
    setBusy(false);
    setMessage({ tone: "info", text: "Reading cancelled. You can type the values or try again." });
  };

  return (
    <div className="space-y-2 rounded-lg border border-leaf-200 bg-leaf-50 p-3">
      <input ref={fileRef} id={inputId} type="file" accept="image/*" className="sr-only" tabIndex={-1} aria-label="Photo of your soil health card"
        disabled={busy}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          // The notice must be accepted first, even if this input was reached some other way.
          if (!seen()) { setAsking(true); return; }
          void read(file);
        }} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" variant="secondary" onClick={choose} disabled={busy || asking}>
          <Camera className="h-4 w-4" aria-hidden />Read from photo
        </Button>
        <p className="min-w-0 basis-full text-xs text-gray-600 sm:basis-0 sm:flex-1">Take or choose a photo of your soil health card and the boxes below fill in. Check every number against your card before saving. Nothing is saved until you press Save.</p>
      </div>
      {asking && (
        <Notice tone="warn" title="Before you send the photo">
          <p>The photo of your card, which shows your name and address, is sent to Google's Gemini to read the numbers. It is not kept by this app.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button type="button" onClick={() => { markSeen(); setAsking(false); fileRef.current?.click(); }}>Continue and choose photo</Button>
            <Button type="button" variant="secondary" onClick={() => setAsking(false)}>Do not send</Button>
          </div>
        </Notice>
      )}
      {busy && (
        <div role="status" className="flex flex-wrap items-center gap-3 text-sm text-gray-800">
          <span>Reading your card. This can take up to two minutes. Please keep this page open.</span>
          <Button type="button" variant="secondary" onClick={cancel}>Cancel reading</Button>
        </div>
      )}
      {summary && <div ref={summaryRef} tabIndex={-1} role="status" aria-live="polite" className="rounded-lg border border-leaf-300 bg-white p-3 text-sm font-semibold text-leaf-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-500">{summary}</div>}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
    </div>
  );
}
