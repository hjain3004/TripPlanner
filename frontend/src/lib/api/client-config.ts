import { createClient } from "./generated/client/client.gen";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

/** The invented answers in `src/mocks` are for tests only, so they have to be asked for by name. */
export const MOCK_MODE = process.env.NEXT_PUBLIC_API_MODE === "mock";

async function mockReadyFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  if (typeof window !== "undefined") await (await import("@/mocks/start")).startMocks();
  return fetch(input, init);
}

// Authenticated planning sessions use the server-owned cookie session. The
// CSRF token is echoed by the mutation helper below; credentials must always
// travel with same-site and local development requests.
export const apiClient = createClient({
  baseUrl: API_BASE,
  credentials: "include",
  // Mock mode only: a page's first request must wait for the mock API to exist.
  ...(MOCK_MODE ? { fetch: mockReadyFetch } : {}),
});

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
