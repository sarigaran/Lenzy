"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useSyncExternalStore } from "react";

import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Profile } from "@/types/account";

function readAuthCookie(): boolean {
  return typeof document !== "undefined" && document.cookie.split("; ").some((c) => c === "lc_auth=1");
}

function subscribe(callback: () => void) {
  window.addEventListener("lc:auth-changed", callback);
  window.addEventListener("focus", callback);
  return () => {
    window.removeEventListener("lc:auth-changed", callback);
    window.removeEventListener("focus", callback);
  };
}

export function notifyAuthChanged() {
  window.dispatchEvent(new Event("lc:auth-changed"));
}

/** Session-aware profile. The lc_auth cookie is a hint only; Frappe decides via `me`. */
export function useAuth() {
  const hasSession = useSyncExternalStore(subscribe, readAuthCookie, () => false);
  const queryClient = useQueryClient();

  const query = useQuery({
    queryKey: queryKeys.me,
    queryFn: async () => (await api.get<Profile>(endpoints.auth.me)).data,
    enabled: hasSession,
    staleTime: 60_000,
    retry: false,
  });

  useEffect(() => {
    const onUnauth = () => {
      queryClient.setQueryData(queryKeys.me, null);
      notifyAuthChanged();
    };
    window.addEventListener("lc:unauthenticated", onUnauth);
    return () => window.removeEventListener("lc:unauthenticated", onUnauth);
  }, [queryClient]);

  const logout = useCallback(async () => {
    await api.auth("logout").catch(() => null);
    queryClient.clear();
    notifyAuthChanged();
  }, [queryClient]);

  return {
    profile: hasSession ? (query.data ?? null) : null,
    isLoggedIn: hasSession && !!query.data,
    isLoading: hasSession && query.isLoading,
    logout,
  };
}
