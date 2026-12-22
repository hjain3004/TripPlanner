/** One reading of every error envelope the API sends, so screens never guess. */
export type ApiFailure = { code: string; message: string; status: number | null };

const FALLBACK = "That request could not be completed. Please try again.";

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

/** Accepts FastAPI `{detail}`, the app's `{code, message}`, and validation lists. */
export function apiFailure(error: unknown, status: number | null = null): ApiFailure {
  if (error instanceof TypeError) {
    return { code: "network", message: "The server could not be reached. Check your connection and try again.", status };
  }
  const body = (error ?? {}) as { detail?: unknown; error?: unknown; code?: unknown; message?: unknown };
  const inner = [body.detail, body.error, body].find(
    (part) => part !== null && typeof part === "object" && !Array.isArray(part) && ("code" in part || "message" in part),
  ) as { code?: unknown; message?: unknown } | undefined;
  if (inner) return { code: text(inner.code) ?? "unknown", message: text(inner.message) ?? FALLBACK, status };
  if (Array.isArray(body.detail)) {
    return { code: "validation", message: "Some of the details were not accepted. Check them and try again.", status };
  }
  return { code: "unknown", message: text(body.detail) ?? FALLBACK, status };
}

/** Thrown by `unwrap`, so React Query's `error` is always this one shape. */
export class ApiError extends Error {
  readonly failure: ApiFailure;
  constructor(failure: ApiFailure) {
    super(failure.message);
    this.name = "ApiError";
    this.failure = failure;
  }
}

/** Turn a generated client result into data, or throw a typed `ApiError`. */
export function unwrap<T>(result: { data?: T; error?: unknown; response?: Response }): T {
  const status = result.response?.status ?? null;
  if (result.error !== undefined || (status !== null && status >= 400)) {
    throw new ApiError(apiFailure(result.error, status));
  }
  return result.data as T;
}

export function failureFrom(error: unknown): ApiFailure {
  return error instanceof ApiError ? error.failure : apiFailure(error);
}
