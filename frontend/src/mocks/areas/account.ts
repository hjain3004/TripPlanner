import type { HttpHandler } from "msw";

/** Mock endpoints owned by the account screens. These win over src/mocks/handlers.ts. */
export const accountHandlers: HttpHandler[] = [];
