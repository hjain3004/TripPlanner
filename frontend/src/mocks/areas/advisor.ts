import type { HttpHandler } from "msw";

/** Mock endpoints owned by the advisor screens. These win over src/mocks/handlers.ts. */
export const advisorHandlers: HttpHandler[] = [];
