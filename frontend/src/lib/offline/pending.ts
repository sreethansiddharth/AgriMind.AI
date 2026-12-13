// How many entries are waiting on this phone to be sent: waiting, being sent, or rejected and not yet discarded, read from the
// "queue" store for the signed-in account (see queue.ts).
import { confirmToast } from "../toast";
import { countByState, countPending } from "./queue";

export async function pendingCount(): Promise<number> {
  return countPending();
}

/** Before signing out: when entries are still waiting, asks first. True means go ahead. Never throws. */
export async function confirmLeaveWithPending(): Promise<boolean> {
  let waiting = 0, rejected = 0;
  try { ({ waiting, rejected } = await countByState()); } catch { waiting = 0; rejected = 0; }
  const n = waiting + rejected;
  if (n <= 0) return true;
  const parts = [waiting > 0 && `${waiting} waiting to be sent`, rejected > 0 && `${rejected} not accepted by the server`].filter(Boolean).join(" and ");
  return confirmToast({
    title: `${n} ${n === 1 ? "change has" : "changes have"} not been sent (${parts}). Sign out and lose ${n === 1 ? "it" : "them"}?`,
    description: "They are only on this phone. Connect to send them first, or discard what you do not need.",
    confirmLabel: "Sign out and lose them",
    cancelLabel: "Stay signed in",
    danger: true,
  });
}
