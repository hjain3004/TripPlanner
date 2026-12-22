import type { HttpHandler } from "msw";

/** Mock endpoints owned by the workspace screens. These win over src/mocks/handlers.ts. */
export const workspaceHandlers: HttpHandler[] = [];
