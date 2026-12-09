import { AlertTriangle, Check, HelpCircle, Info, Sprout, Trash2, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { subscribeToasts, type ToastInput, type ToastTone } from "../lib/toast";

export type { ToastInput, ToastTone } from "../lib/toast";

type ToastItem = ToastInput & { id: number; leaving?: boolean };

const ToastContext = createContext<{ toast: (t: ToastInput) => number; dismiss: (id: number) => void } | null>(null);

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used inside <ToastProvider>");
  return ctx;
}

// Soft tinted cards in the app's palette: the stack's coloured edges show what kind each toast is.
const TONES: Record<ToastTone, { card: string; icon: ReactNode; iconBg: string; title: string; text: string }> = {
  success: { card: "bg-[#e3f5e1] border-leaf-200/80", icon: <Check className="h-4 w-4" strokeWidth={3} />, iconBg: "bg-leaf-600", title: "text-leaf-800", text: "text-leaf-900/70" },
  welcome: { card: "bg-[#e3f5e1] border-leaf-200/80", icon: <Sprout className="h-4 w-4" strokeWidth={2.5} />, iconBg: "bg-gradient-to-br from-leaf-400 to-leaf-600", title: "text-leaf-800", text: "text-leaf-900/70" },
  info: { card: "bg-sky-100 border-sky-200/80", icon: <Info className="h-4 w-4" strokeWidth={3} />, iconBg: "bg-sky-600", title: "text-sky-800", text: "text-sky-900/70" },
  warning: { card: "bg-amber-100 border-amber-200/80", icon: <AlertTriangle className="h-4 w-4" strokeWidth={2.5} />, iconBg: "bg-amber-500", title: "text-amber-800", text: "text-amber-900/70" },
  error: { card: "bg-rose-100 border-rose-200/80", icon: <X className="h-4 w-4" strokeWidth={3} />, iconBg: "bg-rose-600", title: "text-rose-800", text: "text-rose-900/70" },
};

const MAX_TOASTS = 5;      // kept in the stack
const PEEK = 3;            // cards visible behind the front one when collapsed
const STEP = 12;           // how far each card behind peeks out (px)
const GAP = 10;            // space between cards when the stack is spread out
const LEAVE_MS = 220;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const [heights, setHeights] = useState<Record<number, number>>({});
  const [expanded, setExpanded] = useState(false);
  const nextId = useRef(1);

  const settle = (t: ToastItem) => t.onResolve?.(t.kind === "prompt" ? null : false);

  const dismiss = useCallback((id: number) => {
    setItems((list) => list.map((t) => (t.id === id ? { ...t, leaving: true } : t)));
    window.setTimeout(() => {
      setItems((list) => list.filter((t) => t.id !== id));
      setHeights(({ [id]: _, ...rest }) => rest);
    }, LEAVE_MS);
  }, []);

  const toast = useCallback((input: ToastInput) => {
    const id = nextId.current++;
    setItems((list) => {
      // A toast with the same key replaces the older one, so repeated events do not pile up.
      const replaced = input.key ? list.filter((t) => t.key === input.key && !t.leaving) : [];
      replaced.forEach(settle);
      const next = [...list.filter((t) => !replaced.includes(t)), { ...input, id }];
      const dropped = next.slice(0, Math.max(0, next.length - MAX_TOASTS));
      dropped.forEach(settle);
      return next.slice(-MAX_TOASTS);
    });
    return id;
  }, []);

  // Toasts raised outside React (e.g. by the api() helper on every save, delete or error).
  useEffect(() => subscribeToasts((t) => { toast(t); }), [toast]);

  const visible = items.filter((t) => !t.leaving).length;
  useEffect(() => { if (visible <= 1) setExpanded(false); }, [visible]);

  const onHeight = useCallback((id: number, h: number) => setHeights((m) => (m[id] === h ? m : { ...m, [id]: h })), []);

  // Front = newest (last in the list).
  const ordered = [...items].reverse();
  const frontH = heights[ordered[0]?.id] ?? 72;
  let offset = 0;
  const layout = ordered.map((t, i) => {
    const y = expanded ? offset : i * STEP;
    offset += (heights[t.id] ?? frontH) + GAP;
    return { t, i, y };
  });
  const stackHeight = items.length === 0 ? 0 : expanded ? offset - GAP : frontH + Math.min(items.length - 1, PEEK) * STEP;
  const interactive = ordered.some((t) => t.kind === "confirm" || t.kind === "prompt");

  return (
    <ToastContext.Provider value={{ toast, dismiss }}>
      {children}
      <section
        aria-label="Notifications"
        aria-live="polite"
        onMouseEnter={() => visible > 1 && setExpanded(true)}
        onMouseLeave={() => setExpanded(false)}
        className="fixed bottom-5 left-1/2 z-[100] w-[min(92vw,380px)] -translate-x-1/2 transition-[height] duration-300 ease-out"
        style={{ height: stackHeight }}
      >
        {layout.map(({ t, i, y }) => (
          <ToastCard
            key={t.id}
            item={t}
            depth={i}
            y={y}
            expanded={expanded}
            frontHeight={frontH}
            paused={expanded || interactive}
            onHeight={onHeight}
            onClose={() => { settle(t); dismiss(t.id); }}
            onResolve={(v) => { t.onResolve?.(v); dismiss(t.id); }}
          />
        ))}
      </section>
    </ToastContext.Provider>
  );
}

function ToastCard({ item, depth, y, expanded, frontHeight, paused, onHeight, onClose, onResolve }: {
  item: ToastItem; depth: number; y: number; expanded: boolean; frontHeight: number; paused: boolean;
  onHeight: (id: number, h: number) => void; onClose: () => void; onResolve: (v: boolean | string) => void;
}) {
  const tone = TONES[item.tone ?? "info"];
  const isAsk = item.kind === "confirm" || item.kind === "prompt";
  const duration = isAsk ? 0 : item.duration ?? 5000;
  const ref = useRef<HTMLDivElement>(null);
  const [value, setValue] = useState(item.defaultValue ?? "");
  const [mounted, setMounted] = useState(false);

  // Start just below and slide into place.
  useEffect(() => { const f = window.setTimeout(() => setMounted(true), 16); return () => window.clearTimeout(f); }, []);

  // Report the natural height so the stack can spread out neatly on hover.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const report = () => onHeight(item.id, el.scrollHeight);
    report();
    const ro = new ResizeObserver(report);
    ro.observe(el);
    return () => ro.disconnect();
  }, [item.id, onHeight]);

  // Auto-close, paused while the stack is hovered (so it can be read) or a question is waiting.
  const remaining = useRef(duration);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!duration || paused || item.leaving) return;
    const started = Date.now();
    const timer = window.setTimeout(() => close.current(), Math.max(remaining.current, 0));
    return () => { window.clearTimeout(timer); remaining.current -= Date.now() - started; };
  }, [paused, duration, item.leaving]);

  // Escape cancels a question.
  useEffect(() => {
    if (!isAsk) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isAsk, onClose]);

  const hiddenBehind = !expanded && depth > PEEK;
  const collapsedBack = !expanded && depth > 0;
  const scale = expanded ? 1 : 1 - depth * 0.05;
  const enterY = mounted && !item.leaving ? -y : 24;

  return (
    <div
      ref={ref}
      role={item.tone === "error" || isAsk ? "alert" : "status"}
      className={`absolute inset-x-0 bottom-0 rounded-2xl border shadow-[0_10px_30px_-12px_rgba(16,40,20,.25)] backdrop-blur-sm transition-all duration-300 ease-[cubic-bezier(.21,1.02,.73,1)] ${tone.card}`}
      style={{
        transform: `translateY(${enterY}px) scale(${scale})`,
        transformOrigin: "bottom center",
        zIndex: 100 - depth,
        opacity: !mounted || item.leaving || hiddenBehind ? 0 : 1,
        height: collapsedBack ? frontHeight : undefined,
        overflow: collapsedBack ? "hidden" : undefined,
        pointerEvents: hiddenBehind ? "none" : undefined,
      }}
    >
      {/* Round close button on the corner, like the reference design */}
      <button type="button" onClick={onClose} aria-label="Close notification" tabIndex={collapsedBack ? -1 : 0}
        className={`absolute -left-2 -top-2 z-10 inline-flex h-6 w-6 items-center justify-center rounded-full border border-gray-200 bg-white text-gray-500 shadow-sm transition hover:text-gray-900 ${collapsedBack ? "opacity-0" : "opacity-100"}`}>
        <X className="h-3.5 w-3.5" strokeWidth={2.5} />
      </button>

      <div className={`flex items-start gap-3 px-4 py-3.5 transition-opacity duration-200 ${collapsedBack ? "opacity-0" : "opacity-100"}`}>
        <span className={`mt-px inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white shadow-sm ${tone.iconBg}`}>
          {isAsk ? (item.danger ? <Trash2 className="h-4 w-4" strokeWidth={2.5} /> : <HelpCircle className="h-4 w-4" strokeWidth={2.5} />) : tone.icon}
        </span>
        <div className="min-w-0 flex-1 pt-0.5">
          <p className={`text-base font-bold leading-snug tracking-tight ${tone.title}`}>{item.title}</p>
          {item.description && <div className={`mt-0.5 text-sm leading-snug ${tone.text}`}>{item.description}</div>}

          {item.action && (
            <Link to={item.action.to} onClick={onClose}
              className="mt-2 inline-flex items-center gap-1 rounded-lg bg-white/80 px-2.5 py-1 text-xs font-semibold text-leaf-700 ring-1 ring-leaf-200 transition hover:bg-white">
              {item.action.label} <span aria-hidden>→</span>
            </Link>
          )}

          {isAsk && (
            <form className="mt-3 space-y-2.5" onSubmit={(e) => { e.preventDefault(); onResolve(item.kind === "prompt" ? value : true); }}>
              {item.kind === "prompt" && (
                <input autoFocus value={value} onChange={(e) => setValue(e.target.value)} placeholder={item.placeholder}
                  className="block w-full rounded-xl border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 shadow-sm focus:border-leaf-500 focus:outline-none focus:ring-2 focus:ring-leaf-200" />
              )}
              <div className="flex justify-end gap-2">
                <button type="button" onClick={onClose}
                  className="rounded-xl border border-gray-200 bg-white px-3.5 py-1.5 text-sm font-semibold text-gray-700 shadow-sm transition hover:bg-gray-50">
                  {item.cancelLabel ?? "Cancel"}
                </button>
                <button type="submit" autoFocus={item.kind === "confirm"} disabled={item.kind === "prompt" && !value.trim()}
                  className={`rounded-xl px-3.5 py-1.5 text-sm font-semibold text-white shadow-sm transition disabled:opacity-50 ${item.danger ? "bg-rose-600 hover:bg-rose-700" : "bg-leaf-600 hover:bg-leaf-700"}`}>
                  {item.confirmLabel ?? (item.danger ? "Delete" : "OK")}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
