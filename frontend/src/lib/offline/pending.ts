// How many entries are waiting on this phone to be sent: waiting, being sent, or rejected and not yet discarded, read from the
// "queue" store for the signed-in account (see queue.ts).
import { confirmToast } from "../toast";
import { countPending } from "./queue";

export async function pendingCount(): Promise<number> {
  return countPending();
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
