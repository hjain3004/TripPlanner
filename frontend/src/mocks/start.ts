let started: Promise<void> | null = null;

/** Start the mock API once. Never rejects or hangs: the app must load without it. */
export function startMocks(): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve();
  started ??= Promise.race([
    import("./browser").then(async ({ worker }) => {
      await worker.start({ onUnhandledRequest: "bypass", quiet: true });
      (globalThis as unknown as Record<string, unknown>).__msw_worker = worker;
    }),
    new Promise<void>((resolve) => window.setTimeout(resolve, 1500)),
  ]).catch(() => undefined);
  return started;
}
