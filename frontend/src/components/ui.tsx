import { Loader2 } from "lucide-react";
import { useId, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { ApiError, errorMessage } from "../lib/api";
import { useOnline } from "../lib/offline/status";
import { HillWave } from "./Scenery";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

type Variant = "primary" | "secondary" | "danger" | "ghost";
const variants: Record<Variant, string> = {
  primary: "bg-gradient-to-b from-leaf-500 to-leaf-600 text-white shadow-sm shadow-leaf-900/20 hover:from-leaf-600 hover:to-leaf-700 disabled:from-leaf-300 disabled:to-leaf-300 disabled:shadow-none",
  secondary: "bg-white text-leaf-800 border border-leaf-300 hover:bg-leaf-50 disabled:text-gray-400",
  danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300",
  ghost: "text-leaf-700 hover:bg-leaf-100",
};

export function Button({ variant = "primary", busy, needsSignal, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; needsSignal?: boolean }) {
  const online = useOnline();
  const locked = !!needsSignal && !online;   // changes to saved records need a signal: no entry is kept for them
  return (
    <button
      {...rest}
      title={locked ? "Needs a signal" : rest.title}
      disabled={rest.disabled || busy || locked}
      className={cx("inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition active:scale-[.98] focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed",
        variants[variant], className)}
    >
      {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
      {locked && <span className="sr-only"> (Needs a signal)</span>}
    </button>
  );
}

const inputCls = "block w-full min-h-[44px] rounded-xl border border-gray-300 bg-white px-3 py-2 text-base text-gray-900 shadow-sm transition-colors hover:border-leaf-300 focus:border-leaf-500 focus:outline-none focus:ring-2 focus:ring-leaf-200";

export function Field({ label, hint, children, id }: { label: string; hint?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium text-gray-800">{label}</label>
      {children}
      {hint && <p id={id ? `${id}-hint` : undefined} className="text-xs text-gray-500">{hint}</p>}
    </div>
  );
}

export function Input({ label, hint, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  const id = useId();
  return <Field label={label} hint={hint} id={id}><input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...rest} className={cx(inputCls, rest.className)} /></Field>;
}

export function Textarea({ label, hint, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; hint?: ReactNode }) {
  const id = useId();
  return <Field label={label} hint={hint} id={id}><textarea id={id} rows={3} {...rest} className={cx(inputCls, rest.className)} /></Field>;
}

export function Select({ label, hint, options, placeholder, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & {
  label: string; hint?: ReactNode; options: (string | { value: string; label: string })[]; placeholder?: string;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} id={id}>
      <select id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...rest} className={cx(inputCls, rest.className)}>
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {options.map((o) => typeof o === "string"
          ? <option key={o} value={o}>{o}</option>
          : <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );
}

export function Checkbox({ label, hint, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode; hint?: ReactNode }) {
  const id = useId();
  return (
    <div className="flex items-start gap-3">
      <input id={id} type="checkbox" {...rest} className="mt-1 h-5 w-5 rounded border-gray-300 text-leaf-600 focus:ring-leaf-500" />
      <label htmlFor={id} className="text-sm text-gray-800">{label}{hint && <span className="block text-xs text-gray-500">{hint}</span>}</label>
    </div>
  );
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-[28px] border-2 border-white bg-white p-4 shadow-[0_2px_4px_rgba(20,48,74,.05),0_18px_40px_-20px_rgba(20,48,74,.35)] sm:p-5", className)}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="font-display text-xl tracking-tight text-[#14304a]">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

const tones = {
  green: "bg-leaf-100 text-leaf-800", gray: "bg-gray-100 text-gray-700", amber: "bg-amber-100 text-amber-800",
  red: "bg-red-100 text-red-800", blue: "bg-sky-100 text-sky-800",
};
export function Badge({ tone = "gray", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return <span className={cx("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium", tones[tone])}>{children}</span>;
}

const noticeTones = {
  info: "border-sky-200 bg-sky-50 text-sky-900", warn: "border-amber-200 bg-amber-50 text-amber-900",
  error: "border-red-200 bg-red-50 text-red-900", success: "border-leaf-200 bg-leaf-50 text-leaf-900",
};
export function Notice({ tone = "info", title, children }: { tone?: keyof typeof noticeTones; title?: string; children?: ReactNode }) {
  return (
    <div role={tone === "error" ? "alert" : "status"} className={cx("rounded-lg border p-3 text-sm", noticeTones[tone])}>
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className={title ? "mt-1" : ""}>{children}</div>}
    </div>
  );
}

export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  // no connection: say it plainly instead of "No connection. Check your internet..." text from a failed call
  if (error instanceof ApiError && error.status === 0) return <Notice tone="warn" title="This needs a signal.">Connect to the internet and try again.</Notice>;
  return <Notice tone="error">{errorMessage(error)}</Notice>;
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-sm text-gray-600" role="status">
      <Loader2 className="h-5 w-5 animate-spin text-leaf-600" aria-hidden /> {label}
    </div>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center rounded-[28px] border-2 border-dashed border-[#14304a]/15 bg-white/85 px-4 py-10 text-center">
      {icon && <div className="mb-3 inline-flex items-center justify-center">{icon}</div>}
      <p className="font-display text-xl text-[#14304a]">{title}</p>
      {children && <div className="mt-2 max-w-md text-sm text-gray-600">{children}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="font-display text-3xl tracking-tight text-[#14304a] sm:text-4xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm font-medium text-[#14304a]/70">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div role="tablist" className="mb-4 flex w-fit max-w-full gap-1 overflow-x-auto rounded-2xl bg-white/80 p-1 shadow-sm ring-1 ring-[#14304a]/10">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx("whitespace-nowrap rounded-xl px-3.5 py-2 text-sm font-semibold transition",
            value === t.id ? "bg-[#14304a] text-white shadow" : "text-[#14304a]/70 hover:bg-[#14304a]/5 hover:text-[#14304a]")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

const statTones = { green: "bg-leaf-100 text-leaf-700", lime: "bg-lime-100 text-lime-700", rose: "bg-rose-100 text-rose-700", blue: "bg-sky-100 text-sky-700", amber: "bg-amber-100 text-amber-700" };
export function Stat({ label, value, hint, icon, art, tone = "green" }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; art?: ReactNode; tone?: keyof typeof statTones }) {
  return (
    <div className="group relative overflow-hidden rounded-[28px] border-2 border-white bg-white p-4 pb-10 shadow-[0_2px_4px_rgba(20,48,74,.05),0_18px_40px_-20px_rgba(20,48,74,.35)] transition hover:-translate-y-1 hover:shadow-xl">
      <HillWave tone={tone} className="transition group-hover:opacity-100" />
      <div className="relative flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.12em] text-[#14304a]/60">{label}</p>
          <p className="mt-1 font-display text-5xl leading-none text-[#14304a]">{value}</p>
          {hint && <p className="mt-2 text-xs font-semibold text-[#14304a]/60">{hint}</p>}
        </div>
        {art ? <div className="scene-bob shrink-0">{art}</div>
          : icon && <div className={cx("scene-bob inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl shadow-sm", statTones[tone])}>{icon}</div>}
      </div>
    </div>
  );
}

/** Small helper for forms: tracks busy + error around an async action. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(e);
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

export function statusTone(status: string): keyof typeof tones {
  if (["resolved", "active", "verified", "captured", "completed", "done", "hold"].includes(status)) return "green";
  if (["needs_review", "unclassified", "needs_more_info", "recommended", "requested", "pending", "past_due", "watch", "irrigate", "analysing"].includes(status)) return "amber";
  if (["failed", "rejected", "suspended", "warning", "disputed", "harmful"].includes(status)) return "red";
  if (["expert_assigned", "assigned", "preliminary", "referred", "lab_confirmation", "advisory"].includes(status)) return "blue";
  return "gray";
}
