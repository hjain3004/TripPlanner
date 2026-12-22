import { createClient } from "./generated/client/client.gen";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

// Authenticated planning sessions use the server-owned cookie session. The
// CSRF token is echoed by the mutation helper below; credentials must always
// travel with same-site and local development requests.
export const apiClient = createClient({ baseUrl: API_BASE, credentials: "include" });

// Every state-changing request carries the token, so a screen that forgets csrfHeaders()
// (the quick planner's POST /plan) still works for someone who is signed in.
apiClient.interceptors.request.use((request) => {
  if (request.method !== "GET" && !request.headers.has("X-CSRF-Token")) {
    for (const [name, value] of Object.entries(csrfHeaders())) request.headers.set(name, value);
  }
  return request;
});

export function csrfHeaders(): Record<string, string> {
  if (typeof document === "undefined") return {};
  const token = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith("tp_csrf="))
    ?.slice("tp_csrf=".length);
  return token ? { "X-CSRF-Token": decodeURIComponent(token) } : {};
}
