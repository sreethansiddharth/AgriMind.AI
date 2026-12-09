/*
Previous ui.tsx implementation commented out below:
import { Loader2 } from "lucide-react";
import { useId, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { errorMessage } from "../lib/api";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

type Variant = "primary" | "secondary" | "danger" | "ghost";
const variants: Record<Variant, string> = {
  primary: "bg-gradient-to-b from-leaf-500 to-leaf-600 text-white shadow-sm shadow-leaf-900/20 hover:from-leaf-600 hover:to-leaf-700 disabled:from-leaf-300 disabled:to-leaf-300 disabled:shadow-none",
  secondary: "bg-white text-leaf-800 border border-leaf-300 hover:bg-leaf-50 disabled:text-gray-400",
  danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300",
  ghost: "text-leaf-700 hover:bg-leaf-100",
};

export function Button({ variant = "primary", busy, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || busy}
      className={cx("inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition active:scale-[.98] focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed",
        variants[variant], className)}
    >
      {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

const inputCls = "block w-full min-h-[44px] rounded-xl border border-gray-300 bg-white px-3 py-2 text-base text-gray-900 shadow-sm transition-colors hover:border-leaf-300 focus:border-leaf-500 focus:outline-none focus:ring-2 focus:ring-leaf-200";

export function Field({ label, hint, children, id }: { label: string; hint?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium text-gray-800">{label}</label>
      {children}
      {hint && <p className="text-xs text-gray-500">{hint}</p>}
    </div>
  );
}

export function Input({ label, hint, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  const id = useId();
  return <Field label={label} hint={hint} id={id}><input id={id} {...rest} className={cx(inputCls, rest.className)} /></Field>;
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
      <select id={id} {...rest} className={cx(inputCls, rest.className)}>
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
    <section className={cx("rounded-2xl border border-leaf-100/80 bg-white p-4 shadow-card sm:p-5", className)}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-semibold text-gray-900">{title}</h2>}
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
    <div className="flex flex-col items-center rounded-2xl border border-dashed border-leaf-200 bg-gradient-to-b from-white to-leaf-50/70 px-4 py-10 text-center">
      {icon && <div className="mb-3 inline-flex h-16 w-16 items-center justify-center rounded-full bg-leaf-100 text-leaf-600">{icon}</div>}
      <p className="font-semibold text-gray-800">{title}</p>
      {children && <div className="mt-2 max-w-md text-sm text-gray-600">{children}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-gray-900 sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-gray-600">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto border-b border-leaf-100">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx("whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors",
            value === t.id ? "border-leaf-600 text-leaf-800" : "border-transparent text-gray-600 hover:text-leaf-700")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

const statTones = { green: "bg-leaf-100 text-leaf-700", lime: "bg-lime-100 text-lime-700", rose: "bg-rose-100 text-rose-700", blue: "bg-sky-100 text-sky-700", amber: "bg-amber-100 text-amber-700" };
export function Stat({ label, value, hint, icon, tone = "green" }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: keyof typeof statTones }) {
  return (
    <div className="rounded-2xl border border-leaf-100/80 bg-white p-4 shadow-card transition hover:-translate-y-0.5 hover:shadow-lg">
      {icon && <div className={cx("mb-2 inline-flex h-9 w-9 items-center justify-center rounded-xl", statTones[tone])}>{icon}</div>}
      <p className="text-xs font-medium uppercase tracking-wide text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-extrabold tracking-tight text-gray-900">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-gray-500">{hint}</p>}
    </div>
  );
}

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
*/

import { Loader2 } from "lucide-react";
import { useId, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { errorMessage } from "../lib/api";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

type Variant = "primary" | "secondary" | "danger" | "ghost";
const variants: Record<Variant, string> = {
  primary: "bg-gradient-to-b from-leaf-500 to-leaf-600 text-white shadow-sm shadow-leaf-900/20 hover:from-leaf-600 hover:to-leaf-700 disabled:from-leaf-300 disabled:to-leaf-300 disabled:shadow-none dark:from-emerald-600 dark:to-emerald-700 dark:hover:from-emerald-500 dark:hover:to-emerald-600",
  secondary: "bg-white text-leaf-800 border border-leaf-300 hover:bg-leaf-50 disabled:text-gray-400 dark:bg-[#13251a] dark:text-emerald-300 dark:border-[#1e3827] dark:hover:bg-[#1a3324] dark:disabled:text-gray-600",
  danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300 dark:bg-rose-700 dark:hover:bg-rose-600",
  ghost: "text-leaf-700 hover:bg-leaf-100 dark:text-emerald-400 dark:hover:bg-[#13251a]",
};

export function Button({ variant = "primary", busy, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || busy}
      className={cx("inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition active:scale-[.98] focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed",
        variants[variant], className)}
    >
      {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

const inputCls = "block w-full min-h-[44px] rounded-xl border border-gray-300 bg-white px-3 py-2 text-base text-gray-900 shadow-sm transition-colors hover:border-leaf-300 focus:border-leaf-500 focus:outline-none focus:ring-2 focus:ring-leaf-200 dark:border-[#1e3827] dark:bg-[#13251a] dark:text-gray-100 dark:placeholder-gray-500 dark:hover:border-leaf-500 dark:focus:border-leaf-400 dark:focus:ring-leaf-900/40";

export function Field({ label, hint, children, id }: { label: string; hint?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium text-gray-800 dark:text-gray-200">{label}</label>
      {children}
      {hint && <p className="text-xs text-gray-500 dark:text-gray-400">{hint}</p>}
    </div>
  );
}

export function Input({ label, hint, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  const id = useId();
  return <Field label={label} hint={hint} id={id}><input id={id} {...rest} className={cx(inputCls, rest.className)} /></Field>;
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
      <select id={id} {...rest} className={cx(inputCls, rest.className)}>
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
      <input id={id} type="checkbox" {...rest} className="mt-1 h-5 w-5 rounded border-gray-300 text-leaf-600 focus:ring-leaf-500 dark:border-[#1e3827] dark:bg-[#13251a] dark:text-emerald-500" />
      <label htmlFor={id} className="text-sm text-gray-800 dark:text-gray-200">{label}{hint && <span className="block text-xs text-gray-500 dark:text-gray-400">{hint}</span>}</label>
    </div>
  );
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-2xl border border-leaf-100/80 bg-white p-4 shadow-card sm:p-5 dark:border-[#1a3324] dark:bg-[#0e1c13] dark:text-gray-100", className)}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

const tones = {
  green: "bg-leaf-100 text-leaf-800 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border dark:border-emerald-800/50",
  gray: "bg-gray-100 text-gray-700 dark:bg-[#1a3324] dark:text-gray-300",
  amber: "bg-amber-100 text-amber-800 dark:bg-amber-950/70 dark:text-amber-300 dark:border dark:border-amber-800/50",
  red: "bg-red-100 text-red-800 dark:bg-rose-950/70 dark:text-rose-300 dark:border dark:border-rose-800/50",
  blue: "bg-sky-100 text-sky-800 dark:bg-sky-950/70 dark:text-sky-300 dark:border dark:border-sky-800/50",
};
export function Badge({ tone = "gray", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return <span className={cx("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium", tones[tone])}>{children}</span>;
}

const noticeTones = {
  info: "border-sky-200 bg-sky-50 text-sky-900 dark:border-sky-800/60 dark:bg-sky-950/40 dark:text-sky-200",
  warn: "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-800/60 dark:bg-amber-950/40 dark:text-amber-200",
  error: "border-red-200 bg-red-50 text-red-900 dark:border-rose-800/60 dark:bg-rose-950/40 dark:text-rose-200",
  success: "border-leaf-200 bg-leaf-50 text-leaf-900 dark:border-emerald-800/60 dark:bg-emerald-950/40 dark:text-emerald-200",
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
  return <Notice tone="error">{errorMessage(error)}</Notice>;
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-sm text-gray-600 dark:text-gray-400" role="status">
      <Loader2 className="h-5 w-5 animate-spin text-leaf-600 dark:text-emerald-400" aria-hidden /> {label}
    </div>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center rounded-2xl border border-dashed border-leaf-200 bg-gradient-to-b from-white to-leaf-50/70 px-4 py-10 text-center dark:border-[#1a3324] dark:from-[#0e1c13] dark:to-[#07120b]">
      {icon && <div className="mb-3 inline-flex h-16 w-16 items-center justify-center rounded-full bg-leaf-100 text-leaf-600 dark:bg-emerald-950/60 dark:text-emerald-400">{icon}</div>}
      <p className="font-semibold text-gray-800 dark:text-gray-200">{title}</p>
      {children && <div className="mt-2 max-w-md text-sm text-gray-600 dark:text-gray-400">{children}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-gray-900 dark:text-gray-100 sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto border-b border-leaf-100 dark:border-[#1a3324]">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx("whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors",
            value === t.id ? "border-leaf-600 text-leaf-800 dark:border-emerald-500 dark:text-emerald-400" : "border-transparent text-gray-600 hover:text-leaf-700 dark:text-gray-400 dark:hover:text-emerald-300")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

const statTones = { green: "bg-leaf-100 text-leaf-700", lime: "bg-lime-100 text-lime-700", rose: "bg-rose-100 text-rose-700", blue: "bg-sky-100 text-sky-700", amber: "bg-amber-100 text-amber-700" };
export function Stat({ label, value, hint, icon, tone = "green" }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: keyof typeof statTones }) {
  return (
    <div className="rounded-2xl border border-leaf-100/80 bg-white p-4 shadow-card transition hover:-translate-y-0.5 hover:shadow-lg dark:border-[#1a3324] dark:bg-[#0e1c13]">
      {icon && <div className={cx("mb-2 inline-flex h-9 w-9 items-center justify-center rounded-xl", statTones[tone])}>{icon}</div>}
      <p className="text-xs font-medium uppercase tracking-wide text-gray-500 dark:text-gray-400">{label}</p>
      <p className="mt-1 text-2xl font-extrabold tracking-tight text-gray-900 dark:text-gray-100">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">{hint}</p>}
    </div>
  );
}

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
