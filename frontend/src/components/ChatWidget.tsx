import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Loader2, MessageCircle, Send, Trash2, X } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { api, errorMessage } from "../lib/api";
import { useMe } from "../lib/auth";
import { useOnline } from "../lib/offline/status";
import { confirmToast } from "../lib/toast";
import { NeedsSignal } from "./SavedNote";

type Msg = { role: "user" | "assistant"; content: string };
const SUGGESTIONS = [
  "What crops should I grow on my farm?",
  "Do I need to irrigate this week?",
  "Explain my soil test in simple words",
  "Where can I get help for a sick plant?",
];

// Conversations used to be kept in the tab, where the next person to sign in there could see them.
try { sessionStorage.removeItem("am_chat"); } catch { /* storage unavailable */ }

/** Minimal formatting: paragraphs, "- " bullets and **bold**. Text is rendered as text (no HTML injection). */
function Formatted({ text }: { text: string }) {
  const inline = (s: string): ReactNode[] => s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : <Fragment key={i}>{part}</Fragment>);
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = () => {
    if (bullets.length) blocks.push(<ul key={blocks.length} className="list-disc space-y-0.5 pl-5">{bullets.map((b, i) => <li key={i}>{inline(b)}</li>)}</ul>);
    bullets = [];
  };
  for (const line of text.split("\n")) {
    const m = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)/);
    if (m) bullets.push(m[1]);
    else {
      flush();
      if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line.replace(/^#+\s*/, ""))}</p>);
    }
  }
  flush();
  return <div className="space-y-2">{blocks}</div>;
}

export default function ChatWidget() {
  const [open, setOpen] = useState(false);
  const online = useOnline();
  // The conversation is saved with the account on the server, so it is there again after signing out and back in.
  const qc = useQueryClient();
  const { data: me } = useMe();
  const historyKey = ["assistant-history", me?.id];
  const history = useQuery<{ messages: Msg[] }>({ queryKey: historyKey, queryFn: () => api("/assistant/history"), enabled: open && !!me, staleTime: 0 });
  const messages = history.data?.messages ?? [];
  const setMessages = (next: Msg[]) => qc.setQueryData(historyKey, { messages: next });
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const loc = useLocation();
  const status = useQuery({ queryKey: ["assistant-status"], queryFn: () => api("/assistant/status"), enabled: open, staleTime: 60_000 });
  const unavailable = status.data && !status.data.enabled;
  const basic = status.data?.mode === "basic";
  const farmId = loc.pathname.match(/^\/farms\/([0-9a-f-]{36})/)?.[1];

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, open]);

  const send = async (text: string) => {
    const content = text.trim();
    if (!content || busy || history.isLoading || !online) return;   // the assistant needs a signal: nothing is made up offline
    await qc.cancelQueries({ queryKey: historyKey });  // a refresh arriving now would hide the new question
    const next: Msg[] = [...messages, { role: "user", content }];
    setMessages(next);
    setInput("");
    setBusy(true);
    setError(null);
    try {
      // The server adds the earlier turns from what it has saved.
      const r = await api<{ reply: string }>("/assistant/chat", { body: { messages: [{ role: "user", content }], farm_id: farmId ?? null } });
      setMessages([...next, { role: "assistant", content: r.reply }]);
      status.refetch();
    } catch (e) {
      setError(e);
      setMessages(messages); // let the user retry the same question
      setInput(content);
    } finally {
      setBusy(false);
    }
  };

  const clear = async () => {
    if (!(await confirmToast({ title: "Delete this conversation?", description: "It is removed from your account and cannot be brought back.", confirmLabel: "Delete", danger: true }))) return;
    try {
      await api("/assistant/history", { method: "DELETE" });
      setMessages([]);
      setError(null);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <>
      {!open && (
        <button onClick={() => setOpen(true)} aria-label="Open farm assistant"
          className="fixed bottom-20 right-4 z-30 flex h-14 w-14 items-center justify-center rounded-full bg-leaf-600 text-white shadow-lg hover:bg-leaf-700 lg:bottom-6 lg:right-6">
          <MessageCircle className="h-7 w-7" />
        </button>
      )}
      {open && (
        <section role="dialog" aria-label="Farm assistant"
          className="fixed inset-x-2 bottom-20 z-30 flex max-h-[75vh] flex-col overflow-hidden rounded-2xl border border-leaf-200 bg-white shadow-2xl sm:inset-x-auto sm:right-4 sm:w-[380px] lg:bottom-6 lg:right-6">
          <header className="flex items-center gap-2 bg-leaf-700 px-4 py-3 text-white">
            <Bot className="h-5 w-5" />
            <div className="flex-1"><p className="font-semibold leading-tight">Farm assistant</p><p className="text-xs text-leaf-100">AI can make mistakes — check important advice</p></div>
            {messages.length > 0 && <button aria-label="Clear conversation" onClick={clear} className="rounded p-1.5 hover:bg-leaf-600"><Trash2 className="h-4 w-4" /></button>}
            <button aria-label="Close assistant" onClick={() => setOpen(false)} className="rounded p-1.5 hover:bg-leaf-600"><X className="h-5 w-5" /></button>
          </header>
          <div className="flex-1 space-y-3 overflow-y-auto p-3 text-sm" aria-live="polite">
            <NeedsSignal what="The farm assistant" />
            {unavailable && (
              <div role="status" className="rounded-lg border border-amber-200 bg-amber-50 p-2 text-amber-900">
                The assistant is switched off on this server.
              </div>
            )}
            {basic && (
              <div role="status" className="rounded-lg border border-sky-200 bg-sky-50 p-2 text-xs text-sky-900">
                Basic mode: I answer common questions (crops, irrigation, weather, soil, sick plants, your farms) from your farm data. Free-form chat needs an AI key on the server.
              </div>
            )}
            {status.data?.configured && status.data.monthly_limit != null && (
              <p className="text-xs text-gray-500">{status.data.used_this_month} of {status.data.monthly_limit} questions used this month</p>
            )}
            {messages.length === 0 && (
              <div className="space-y-2">
                <p className="text-gray-700">Namaste! Ask me about your crops, weather, irrigation, soil or plant problems. You can write in your own language.</p>
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => send(s)} className="block w-full rounded-lg border border-leaf-200 px-3 py-2 text-left text-leaf-800 hover:bg-leaf-50">{s}</button>
                ))}
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} translate="no" className={m.role === "user" ? "ml-10 rounded-2xl rounded-br-sm bg-leaf-600 px-3 py-2 text-white" : "mr-6 rounded-2xl rounded-bl-sm bg-gray-100 px-3 py-2 text-gray-900"}>
                {m.role === "assistant" ? <Formatted text={m.content} /> : <p className="whitespace-pre-wrap">{m.content}</p>}
              </div>
            ))}
            {busy && <p className="flex items-center gap-2 text-gray-500"><Loader2 className="h-4 w-4 animate-spin" />Looking at your farm data…</p>}
            {error != null && (
              <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-2 text-red-900">
                {errorMessage(error)}
                {/* {error instanceof ApiError && error.code === "upgrade_required" && <> <Link to="/billing" className="font-semibold underline">See plans</Link></>} */}
              </div>
            )}
            <div ref={endRef} />
          </div>
          <form className="flex items-end gap-2 border-t p-2" onSubmit={(e) => { e.preventDefault(); send(input); }}>
            <textarea aria-label="Your question" rows={1} value={input} maxLength={4000} onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }}
              placeholder="Type your question…" className="max-h-32 min-h-[44px] flex-1 resize-none rounded-lg border-gray-300 text-base" />
            <button type="submit" disabled={busy || !online || !input.trim() || !!unavailable} aria-label="Send" className="flex h-11 w-11 items-center justify-center rounded-lg bg-leaf-600 text-white disabled:bg-leaf-300"><Send className="h-5 w-5" /></button>
          </form>
        </section>
      )}
    </>
  );
}
