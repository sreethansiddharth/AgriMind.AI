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
  // Kept in memory too, so "Not now" still hides the banner for this visit when storage is blocked.
  const [dismissed, setDismissed] = useState(false);
  const show = !!me && !me.mfa_required && !me.mfa_enabled && !dismissed && !snoozed(me.id);
  const dismiss = () => {
    if (!me) return;
    try { localStorage.setItem(key(me.id), new Date().toISOString().slice(0, 10)); } catch { /* storage blocked: the in-memory flag below covers this visit */ }
    setDismissed(true);
  };
  return { show, dismiss };
}
