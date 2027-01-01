"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  apiClient,
  authConfigAuthConfigGet,
  clerkSignInAuthClerkPost,
  csrfHeaders,
  loginAuthLoginPost,
  logoutAuthLogoutPost,
  meAuthMeGet,
  registerAuthRegisterPost,
  type AuthConfigOut,
  type UserOut,
} from "@/lib/api";
import { unwrap } from "@/lib/api/failure";
import { signOutOfClerk } from "@/lib/auth/clerk";

export const SESSION_KEY = ["auth-me"] as const;

export type SessionState = {
  status: "loading" | "signed-in" | "signed-out" | "unavailable";
  user: UserOut | null;
  retry: () => void;
};

/** Who is signed in. The cookie is HttpOnly, so the server is the only source. */
export function useSession(): SessionState {
  const query = useQuery({
    queryKey: SESSION_KEY,
    retry: false,
    staleTime: 60_000,
    queryFn: async () => {
      const result = await meAuthMeGet({ client: apiClient });
      if (result.response?.status === 401) return null;
      return unwrap(result) ?? null;
    },
  });
  const status = query.isPending ? "loading" : query.isError ? "unavailable" : query.data ? "signed-in" : "signed-out";
  return { status, user: query.data ?? null, retry: () => void query.refetch() };
}

/** How this site signs people in: its own form, or Clerk. */
export function useAuthConfig() {
  return useQuery({
    queryKey: ["auth-config"],
    staleTime: Infinity,
    queryFn: async (): Promise<AuthConfigOut> => unwrap(await authConfigAuthConfigGet({ client: apiClient })),
  });
}

/** Trades a Clerk session token for this site's own session. */
export function useClerkExchange() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (token: string) =>
      unwrap(await clerkSignInAuthClerkPost({ client: apiClient, headers: { Authorization: `Bearer ${token}` } })),
    onSuccess: (user) => {
      queryClient.clear();
      queryClient.setQueryData(SESSION_KEY, user);
    },
  });
}

export function useSignIn() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { mode: "sign-in" | "register"; email: string; password: string }) => {
      const body = { email: vars.email, password: vars.password };
      if (vars.mode === "register") unwrap(await registerAuthRegisterPost({ client: apiClient, body }));
      return unwrap(await loginAuthLoginPost({ client: apiClient, body }));
    },
    onSuccess: (user) => {
      // Nothing cached for a previous visitor may survive a change of account.
      queryClient.clear();
      queryClient.setQueryData(SESSION_KEY, user);
    },
  });
}

export function useSignOut() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      unwrap(await logoutAuthLogoutPost({ client: apiClient, headers: csrfHeaders() }));
      await signOutOfClerk();
    },
    onSuccess: () => {
      queryClient.clear();
      queryClient.setQueryData(SESSION_KEY, null);
    },
  });
}
