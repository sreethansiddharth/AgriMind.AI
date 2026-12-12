// How many entries are waiting on this phone to be sent. Task 4 (the queue) replaces this with the real count,
// read from the "queue" store for the signed-in account. Until then nothing can be waiting.
import { confirmToast } from "../toast";

export async function pendingCount(): Promise<number> {
  return 0;
}

/** Before signing out: when entries are still waiting, asks first. True means go ahead. Never throws. */
export async function confirmLeaveWithPending(): Promise<boolean> {
  let n = 0;
  try { n = await pendingCount(); } catch { n = 0; }
  if (n <= 0) return true;
  return confirmToast({
    title: `${n} ${n === 1 ? "change has" : "changes have"} not been sent. Sign out and lose ${n === 1 ? "it" : "them"}?`,
    description: "They are only on this phone. Connect to send them first.",
    confirmLabel: "Sign out and lose them",
    cancelLabel: "Stay signed in",
    danger: true,
  });
}
