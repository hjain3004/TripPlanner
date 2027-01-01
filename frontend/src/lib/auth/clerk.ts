"use client";

/*
 * Clerk in the browser only (owner's choice, 2027-01-01). Clerk draws the sign-in and sign-up
 * screens and handles email checks, password resets and two-step sign-in. This file loads its two
 * scripts from the site's own Clerk Frontend API (the host the publishable key names), and trades
 * Clerk's session token for this site's own session cookie (POST /auth/clerk).
 */

type ClerkSession = { getToken: (options?: { skipCache?: boolean }) => Promise<string | null> };

export type ClerkInstance = {
  load: (options: { ui: { ClerkUI: unknown } }) => Promise<void>;
  isSignedIn: boolean;
  session: ClerkSession | null | undefined;
  mountSignIn: (node: HTMLDivElement, props?: Record<string, unknown>) => void;
  unmountSignIn: (node: HTMLDivElement) => void;
  addListener: (callback: (state: { session?: ClerkSession | null }) => void) => () => void;
  signOut: () => Promise<void>;
};

declare global {
  interface Window {
    Clerk?: ClerkInstance;
    __internal_ClerkUICtor?: unknown;
  }
}

// Majors pinned on purpose: a new major can change the API this file uses.
const UI_PATH = "/npm/@clerk/ui@1/dist/ui.browser.js";
const SDK_PATH = "/npm/@clerk/clerk-js@6/dist/clerk.browser.js";

/** The Frontend API host a publishable key names: base64 of "<host>$". Null when malformed. */
export function frontendApiHost(publishableKey: string): string | null {
  const encoded = publishableKey.replace(/^pk_(live|test)_/, "");
  if (encoded === publishableKey) return null;
  let decoded: string;
  try {
    decoded = atob(encoded);
  } catch {
    return null;
  }
  if (!decoded.endsWith("$")) return null;
  const host = decoded.slice(0, -1);
  return /^[a-z0-9.-]+$/.test(host) ? host : null;
}

function addScript(src: string, attributes: Record<string, string> = {}): Promise<void> {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${src}"]`);
    if (existing?.dataset.loaded === "true") return resolve();
    const script = existing ?? document.createElement("script");
    script.src = src;
    script.crossOrigin = "anonymous";
    script.async = true;
    for (const [name, value] of Object.entries(attributes)) script.setAttribute(name, value);
    script.addEventListener("load", () => {
      script.dataset.loaded = "true";
      resolve();
    });
    script.addEventListener("error", () => reject(new Error("Clerk could not be loaded")));
    if (!existing) document.head.appendChild(script);
  });
}

let loading: Promise<ClerkInstance> | null = null;

/** Loads Clerk once per page. */
export function loadClerk(publishableKey: string): Promise<ClerkInstance> {
  const host = frontendApiHost(publishableKey);
  if (!host) return Promise.reject(new Error("The sign-in service is not set up"));
  loading ??= (async () => {
    await addScript(`https://${host}${UI_PATH}`);
    await addScript(`https://${host}${SDK_PATH}`, { "data-clerk-publishable-key": publishableKey });
    const clerk = window.Clerk;
    if (!clerk) throw new Error("Clerk could not be loaded");
    await clerk.load({ ui: { ClerkUI: window.__internal_ClerkUICtor } });
    return clerk;
  })().catch((error: unknown) => {
    loading = null;
    throw error;
  });
  return loading;
}

/** A fresh session token, for the exchange and for proving it's you before deleting the account. */
export async function freshClerkToken(): Promise<string | null> {
  const clerk = window.Clerk;
  return clerk?.session ? clerk.session.getToken({ skipCache: true }) : null;
}

/** Signs out of Clerk as well, when it was loaded on this page. */
export async function signOutOfClerk(): Promise<void> {
  await window.Clerk?.signOut().catch(() => undefined);
}
