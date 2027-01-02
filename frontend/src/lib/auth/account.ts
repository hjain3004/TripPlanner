import type { QueryClient } from "@tanstack/react-query";
import {
  apiClient,
  changePasswordAccountPasswordPost,
  csrfHeaders,
  deleteAccountAccountDeletePost,
  exportAccountAccountExportPost,
} from "@/lib/api";
import { ApiError, apiFailure, failureFrom, unwrap, type ApiFailure } from "@/lib/api/failure";
import { SESSION_KEY } from "@/lib/auth/use-session";

/*
 * What people can do with their own account (backend/api/account.py).
 * These are plain functions, not React Query mutations: a mutation keeps its variables in the
 * cache for minutes, and here the variables are passwords.
 */

export const MIN_PASSWORD = 12;
export const MAX_PASSWORD = 256;

class LimitedError extends ApiError {
  readonly waitSeconds: number | null;
  constructor(failure: ApiFailure, waitSeconds: number | null) {
    super(failure);
    this.waitSeconds = waitSeconds;
  }
}

function settle<T>(result: { data?: T; error?: unknown; response?: Response }): T {
  if (result.response?.status === 429) {
    const seconds = Number(result.response.headers.get("Retry-After"));
    throw new LimitedError(apiFailure(result.error, 429), seconds > 0 ? seconds : null);
  }
  return unwrap(result);
}

export type AccountFile = { text: string; filename: string };

/** The server names the file. When another origin hides that header, the same name is rebuilt from the file's own date. */
export function exportFilename(disposition: string | null, text: string): string {
  const named = /filename="([\w.-]+\.json)"/.exec(disposition ?? "")?.[1];
  if (named) return named;
  const day = /"exported_at"\s*:\s*"(\d{4}-\d{2}-\d{2})T/.exec(text)?.[1];
  return day ? `cardinerary-data-${day}.json` : "cardinerary-data.json";
}

/** Everything stored about the signed-in person, exactly as the server wrote it. */
export async function exportAccount(): Promise<AccountFile> {
  const result = await exportAccountAccountExportPost({ client: apiClient, headers: csrfHeaders(), parseAs: "text" });
  const text = settle(result) as unknown as string;
  return { text, filename: exportFilename(result.response?.headers.get("Content-Disposition") ?? null, text) };
}

/** The answer replaces the session and CSRF cookies; every request reads the CSRF cookie afresh. */
export async function changePassword(current: string, next: string): Promise<void> {
  settle(await changePasswordAccountPasswordPost({
    client: apiClient,
    headers: csrfHeaders(),
    body: { current_password: current, new_password: next },
  }));
}

/** With a password, or, when Clerk signs people in, with a fresh Clerk token as the proof. */
export async function deleteAccount(proof: { password: string } | { clerkToken: string }): Promise<void> {
  const headers = "clerkToken" in proof ? { ...csrfHeaders(), Authorization: `Bearer ${proof.clerkToken}` } : csrfHeaders();
  const body = "password" in proof ? { password: proof.password } : {};
  settle(await deleteAccountAccountDeletePost({ client: apiClient, headers, body }));
}

/** Drop everything held for the person who was signed in, and show the page as signed out. */
export async function forgetVisitor(queryClient: QueryClient): Promise<void> {
  // An answer still on its way must not put anything back.
  await queryClient.cancelQueries();
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== SESSION_KEY[0] });
  queryClient.getMutationCache().clear();
  queryClient.setQueryData(SESSION_KEY, null);
}

export type AccountProblem = {
  kind: "signed-out" | "password" | "other";
  message: string;
  /** False when the request may have gone through although no clear answer came back. */
  refused: boolean;
};

function waitText(seconds: number | null): string {
  if (seconds === null) return "a few minutes";
  const minutes = Math.ceil(seconds / 60);
  return minutes <= 1 ? "a minute" : `${minutes} minutes`;
}

export function accountProblem(error: unknown): AccountProblem {
  const { code, message, status } = failureFrom(error);
  const refused = status !== null && status >= 400 && status < 500;
  if (status === 401) return { kind: "signed-out", message: "Your sign-in has ended. Sign in again to carry on.", refused };
  if (code === "PASSWORD_INCORRECT") {
    // The server gives one answer for a wrong password and for a locked account, on purpose.
    return { kind: "password", message: "That password didn’t work. After 10 wrong attempts, wait 15 minutes: until then even the right one is refused.", refused };
  }
  if (status === 429) {
    const seconds = error instanceof LimitedError ? error.waitSeconds : null;
    return { kind: "other", message: `Too many tries in a short time. Wait ${waitText(seconds)}, then try again.`, refused };
  }
  if (status === 403) return { kind: "other", message: "This page is out of date. Reload it, then try again.", refused };
  return { kind: "other", message, refused };
}

export type PasswordFields = { current: string; next: string; repeat: string };
export type PasswordErrors = Partial<Record<keyof PasswordFields, string>>;

/** The server's own rules, plus typing the new password twice: there is no email reset for a typo. */
export function passwordErrors({ current, next, repeat }: PasswordFields): PasswordErrors {
  const errors: PasswordErrors = {};
  // Characters as the server counts them, so an emoji is one.
  const length = Array.from(next).length;
  if (current === "") errors.current = "Enter the password you use now.";
  if (length < MIN_PASSWORD) errors.next = `Use at least ${MIN_PASSWORD} characters.${length > 0 ? ` This has ${length}.` : ""}`;
  else if (length > MAX_PASSWORD) errors.next = `Use at most ${MAX_PASSWORD} characters.`;
  else if (repeat !== next) errors.repeat = "This doesn’t match the new password.";
  return errors;
}
