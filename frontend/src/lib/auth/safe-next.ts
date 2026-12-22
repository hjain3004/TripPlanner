/** Only same-site paths may follow sign-in; anything else goes to the fallback. */
export function safeNext(raw: string | null | undefined, fallback = "/trips"): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || /[\\\u0000-\u001f]/.test(raw)) return fallback;
  if (raw === "/sign-in" || raw.startsWith("/sign-in?")) return fallback;
  return raw;
}

export function signInHref(next: string): string {
  return `/sign-in?next=${encodeURIComponent(next)}`;
}
