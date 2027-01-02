import { QueryClient } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { ApiError } from "../src/lib/api/failure";
import { accountProblem, changePassword, deleteAccount, exportAccount, exportFilename, forgetVisitor, passwordErrors } from "../src/lib/auth/account";
import { SESSION_KEY } from "../src/lib/auth/use-session";
import { handlers } from "../src/mocks/handlers";

const server = setupServer(...handlers);
beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  vi.unstubAllGlobals();
});
afterAll(() => server.close());

const problemOf = async (work: Promise<unknown>) => accountProblem(await work.then(() => { throw new Error("expected a failure"); }, (error: unknown) => error));

describe("the new password's rules", () => {
  const good = { current: "old password", next: "four unrelated words", repeat: "four unrelated words" };

  it("accepts what the server accepts", () => {
    expect(passwordErrors(good)).toEqual({});
    expect(passwordErrors({ ...good, next: "x".repeat(12), repeat: "x".repeat(12) })).toEqual({});
    expect(passwordErrors({ ...good, next: "x".repeat(256), repeat: "x".repeat(256) })).toEqual({});
  });

  it("names each field that needs attention", () => {
    expect(passwordErrors({ current: "", next: "", repeat: "" })).toEqual({ current: "Enter the password you use now.", next: "Use at least 12 characters." });
    expect(passwordErrors({ ...good, next: "x".repeat(11) }).next).toContain("This has 11.");
    expect(passwordErrors({ ...good, next: "x".repeat(257) }).next).toContain("at most 256");
    expect(passwordErrors({ ...good, repeat: "four unrelated word" })).toEqual({ repeat: "This doesn’t match the new password." });
  });

  it("counts characters as the server does, so an emoji is one", () => {
    expect(passwordErrors({ ...good, next: "🗻".repeat(6), repeat: "🗻".repeat(6) }).next).toContain("This has 6.");
  });
});

describe("downloading the data", () => {
  it("keeps the server's file name and its exact text", async () => {
    const body = '{"user":{"email":"a@example.com"},"big":12345678901234567890,"exported_at":"2026-12-24T01:02:03Z"}';
    server.use(http.post("*/account/export", () => new HttpResponse(body, {
      headers: { "Content-Type": "application/json", "Content-Disposition": 'attachment; filename="cardinerary-data-2026-12-24.json"' },
    })));
    expect(await exportAccount()).toEqual({ text: body, filename: "cardinerary-data-2026-12-24.json" });
  });

  it("rebuilds the same name when the header is hidden, and ignores an odd one", () => {
    const text = '{"exported_at": "2026-12-24T01:02:03Z"}';
    expect(exportFilename(null, text)).toBe("cardinerary-data-2026-12-24.json");
    expect(exportFilename('attachment; filename="../../evil.html"', text)).toBe("cardinerary-data-2026-12-24.json");
    expect(exportFilename(null, "{}")).toBe("cardinerary-data.json");
  });
});

describe("changing the password and deleting the account", () => {
  it("sends the CSRF token that is in the cookie at that moment", async () => {
    const seen: (string | null)[] = [];
    vi.stubGlobal("document", { cookie: "tp_csrf=first" });
    server.use(
      http.post("*/account/password", ({ request }) => {
        seen.push(request.headers.get("X-CSRF-Token"));
        document.cookie = "tp_csrf=second";
        return new HttpResponse(null, { status: 204 });
      }),
      http.post("*/account/delete", ({ request }) => {
        seen.push(request.headers.get("X-CSRF-Token"));
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await changePassword("old password", "four unrelated words");
    await deleteAccount({ password: "four unrelated words" });
    expect(seen).toEqual(["first", "second"]);
  });

  it("explains a wrong password together with the lockout", async () => {
    for (const work of [changePassword("wrong-password", "four unrelated words"), deleteAccount({ password: "wrong-password" })]) {
      const problem = await problemOf(work);
      expect(problem).toMatchObject({ kind: "password", refused: true });
      expect(problem.message).toContain("After 10 wrong attempts, wait 15 minutes");
    }
  });

  it("says how long a rate limit lasts", async () => {
    const limited = (headers?: Record<string, string>) => http.post("*/account/delete", () =>
      HttpResponse.json({ detail: { code: "RATE_LIMITED", message: "Too many requests." } }, { status: 429, headers }));
    server.use(limited({ "Retry-After": "90" }));
    expect((await problemOf(deleteAccount({ password: "x" }))).message).toContain("Wait 2 minutes");
    server.use(limited());
    expect((await problemOf(deleteAccount({ password: "x" }))).message).toContain("Wait a few minutes");
  });

  it("tells an expired sign-in, a stale page and an unclear answer apart", () => {
    const of = (status: number | null, code = "unknown") => accountProblem(new ApiError({ code, message: "m", status }));
    expect(of(401)).toMatchObject({ kind: "signed-out", refused: true });
    expect(of(403)).toMatchObject({ kind: "other", refused: true, message: "This page is out of date. Reload it, then try again." });
    expect(of(502).refused).toBe(false);
    expect(accountProblem(new TypeError("Failed to fetch")).refused).toBe(false);
  });
});

describe("forgetting the visitor", () => {
  it("drops personal data, even an answer still on its way, and leaves the page signed out", async () => {
    const client = new QueryClient();
    client.setQueryData(SESSION_KEY, { id: "u1", email: "a@example.com", status: "active" });
    client.setQueryData(["wallet"], [{ nickname: "Travel card" }]);
    let answer: (value: string) => void = () => undefined;
    const late = client.fetchQuery({ queryKey: ["trips"], queryFn: () => new Promise<string>((resolve) => { answer = resolve; }) }).catch(() => undefined);
    await forgetVisitor(client);
    answer("a trip");
    await late;
    expect(client.getQueryCache().getAll().map((query) => query.queryKey)).toEqual([[...SESSION_KEY]]);
    expect(client.getQueryData(SESSION_KEY)).toBeNull();
    client.clear();
  });
});

describe("deleting an account signed in through Clerk", () => {
  it("sends a fresh Clerk token as proof and no password", async () => {
    const seen: { auth: string | null; body: unknown }[] = [];
    vi.stubGlobal("document", { cookie: "tp_csrf=token" });
    server.use(
      http.post("*/account/delete", async ({ request }) => {
        seen.push({ auth: request.headers.get("Authorization"), body: await request.json() });
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await deleteAccount({ clerkToken: "clerk-session-token" });
    expect(seen).toEqual([{ auth: "Bearer clerk-session-token", body: {} }]);
  });
});
