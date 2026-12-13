import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError, SESSION_ERROR_CODES, setRequestGate } from "./api";
import { forgetAll } from "./kept";
import { confirmLeaveWithPending } from "./offline/pending";
import { accountSignedIn, cachedMe, clearSignOutPending, isSignOutPending, markSignOutPending, sessionEnded, signOutPendingFast } from "./offline/persist";
import { isOnline, onBackOnline } from "./offline/status";
import { notify } from "./toast";
import { removeThisDevice } from "./push";

export type Me = {
  id: string;
  email: string | null;
  email_verified: boolean;
  phone: string | null;
  phone_verified: boolean;
  verified: boolean;
  status: string;
  has_password: boolean;
  mfa_enabled: boolean;
  mfa_required: boolean;
  platform_roles: string[];
  profile: {
    display_name: string;
    preferred_language: string;
    country: string | null;
    state: string | null;
    district: string | null;
    locality: string | null;
    units: string;
    notification_prefs: Record<string, { in_app: boolean; email: boolean }>;
  };
  organisations: { id: string; name: string; role: string; status: string }[];
  session: { id: string; mfa_verified: boolean } | null;
};

// ---- a sign-out that happened offline: the server still has the session until the logout call gets through ----
let finishing: Promise<void> | null = null;

/** Repeats the logout call when one is pending and there is a signal. Nothing else may talk to the server before it is done. */
export function finishPendingSignOut(): Promise<void> {
  if (!isOnline()) return Promise.resolve();
  if (!finishing) {
    finishing = (async () => {
      if (!(await isSignOutPending())) return;
      try {
        await api("/auth/logout", { method: "POST", toast: false });
        await clearSignOutPending();
      } catch (e) {
        if (e instanceof ApiError && e.status !== 0) await clearSignOutPending();   // 401: already signed out
      }
    })().finally(() => { finishing = null; });
  }
  return finishing;
}
// api() waits for this before every request except the logout itself (cheap check first: a flag in localStorage)
setRequestGate(async () => { if (signOutPendingFast()) await finishPendingSignOut(); });
onBackOnline(() => { void finishPendingSignOut(); });

/** True while a sign-out is waiting for a signal. */
export function useSignOutPending(): boolean {
  const [pending, setPending] = useState(signOutPendingFast());
  useEffect(() => {
    const check = () => { void isSignOutPending().then(setPending); };
    check();
    window.addEventListener("am-signout-pending", check);
    window.addEventListener("online", check);
    return () => { window.removeEventListener("am-signout-pending", check); window.removeEventListener("online", check); };
  }, []);
  return pending;
}

const isMe = (x: unknown): x is Me => !!x && typeof x === "object" && typeof (x as { id?: unknown }).id === "string";

export function useMe() {
  return useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: async () => {
      await finishPendingSignOut();
      try {
        const me = await api<Me>("/auth/me");
        // not an account (a hotspot's page, an empty answer): no connection, and nothing saved may change
        if (!isMe(me)) throw new ApiError(0, "network_error", "No connection. Check your internet and try again.");
        await accountSignedIn(me, true);   // puts back this account's saved data; removes another account's
        return me;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          if (SESSION_ERROR_CODES.has(e.code)) sessionEnded();   // signed out for real: saved data is removed
          return null;
        }
        if (e instanceof ApiError && e.status === 0) {
          // No connection: a person who was signed in stays signed in, using the saved copy of /auth/me.
          // When the connection returns, the app asks the server again (a real 401 then signs out as usual).
          const saved = (await isSignOutPending()) ? null : await cachedMe<Me>();
          if (saved) {
            await accountSignedIn(saved);
            return saved;
          }
        }
        throw e;
      }
    },
    staleTime: 60_000,
    retry: false,
  });
}

export function useSignOut() {
  const qc = useQueryClient();
  return async () => {
    if (!(await confirmLeaveWithPending())) return;   // entries still waiting on this phone: ask first
    let offline = false;
    try {
      await removeThisDevice();
      await api("/auth/logout", { method: "POST" });
    } catch (e) {
      // No signal: the session is still valid on the server. Remember to log out as soon as there is one.
      if (e instanceof ApiError && e.status === 0) offline = true;
      else throw e;
    } finally {
      if (offline) {
        await markSignOutPending();
        notify({ tone: "info", title: "You are offline: you will be fully signed out when you reconnect." });
      }
      qc.clear();
      await forgetAll();
      window.location.href = "/login";
    }
  };
}

export const hasRole = (me: Me | null | undefined, role: string) => !!me?.platform_roles.includes(role);
