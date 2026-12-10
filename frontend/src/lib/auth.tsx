import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./api";
import { forgetAll } from "./kept";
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
        return await api<Me>("/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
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
