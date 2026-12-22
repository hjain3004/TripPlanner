import type { HttpHandler } from "msw";

/** Mock endpoints owned by the trips screens. These win over src/mocks/handlers.ts. */
export const tripsHandlers: HttpHandler[] = [];
