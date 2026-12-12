import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, SESSION_ERROR_CODES } from "./api";
import { forgetAll } from "./kept";
import { confirmLeaveWithPending } from "./offline/pending";
import { accountSignedIn, cachedMe, sessionEnded } from "./offline/persist";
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

export function useMe() {
  return useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        const me = await api<Me>("/auth/me");
        await accountSignedIn(me);   // puts back this account's saved data; removes another account's
        return me;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          if (SESSION_ERROR_CODES.has(e.code)) sessionEnded();   // signed out for real: saved data is removed
          return null;
        }
        if (e instanceof ApiError && e.status === 0) {
          // No connection: a person who was signed in stays signed in, using the saved copy of /auth/me.
          // When the connection returns, the app asks the server again (a real 401 then signs out as usual).
          const saved = await cachedMe<Me>();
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
    try {
      await removeThisDevice();
      await api("/auth/logout", { method: "POST" });
    } finally {
      qc.clear();
      await forgetAll();
      window.location.href = "/login";
    }
  };
}

export const hasRole = (me: Me | null | undefined, role: string) => !!me?.platform_roles.includes(role);
