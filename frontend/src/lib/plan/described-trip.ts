import { planPlanPost } from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";

/** What a traveler wrote, by the plan it started, for this page visit only (never stored). */
const written = new Map<string, string>();

export function requestFor(jobId: string): string | null {
  return written.get(jobId) ?? null;
}

/** Starts a plan from the traveler's own words, and from the place they picked when asked. */
export async function planFromWords(words: string, destination?: string): Promise<string> {
  const { job_id } = unwrap(await planPlanPost({
    client: apiClient,
    headers: csrfHeaders(),
    body: destination ? { raw_request: words, destination } : { raw_request: words },
  }));
  if (!job_id) throw new Error("the server started no plan");
  written.set(job_id, words);
  return `/plan?job=${encodeURIComponent(job_id)}`;
}
