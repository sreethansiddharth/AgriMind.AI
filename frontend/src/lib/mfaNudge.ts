import { useState } from "react";
import type { Me } from "./auth";

// The "Not now" choice is not sensitive, so it lives in localStorage (it survives a reload).
const DAYS = 30;
const key = (userId: string) => `am_mfa_nudge_${userId}`;

function snoozed(userId: string): boolean {
  try {
    const saved = localStorage.getItem(key(userId));
    const then = saved ? Date.parse(saved) : NaN;
    return !Number.isNaN(then) && Date.now() - then < DAYS * 86_400_000;
  } catch {
    return false;
  }
}

/** True when this user should see the "protect your account" banner right now. */
export function useMfaNudge(me: Me | null | undefined) {
  const [, bump] = useState(0);
  const show = !!me && !me.mfa_required && !me.mfa_enabled && !snoozed(me.id);
  const dismiss = () => {
    if (!me) return;
    try { localStorage.setItem(key(me.id), new Date().toISOString().slice(0, 10)); } catch { /* storage blocked: hide for this visit only */ }
    bump((n) => n + 1);
  };
  return { show, dismiss };
}
