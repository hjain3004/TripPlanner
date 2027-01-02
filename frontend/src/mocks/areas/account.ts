import { http, HttpResponse, type HttpHandler } from "msw";

/** Mock endpoints owned by the account screens. These win over src/mocks/handlers.ts. */
export const accountHandlers: HttpHandler[] = [
  // Same body as the shared mock, with the filename header the real API sends.
  http.post("*/account/export", () => {
    const exportedAt = new Date().toISOString();
    return HttpResponse.json(
      { user: { id: "msw-user-001", email: "student@example.com", created_at: "2026-10-01T00:00:00Z", status: "active" }, wallet_entries: [], trips: [], exported_at: exportedAt },
      { headers: { "Content-Disposition": `attachment; filename="cardinerary-data-${exportedAt.slice(0, 10)}.json"` } },
    );
  }),
];
