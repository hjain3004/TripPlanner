import { redirect } from "next/navigation";
import { seatPage } from "@/components/journey/seat-page";

/** Read once, while the site is built, like the films' check on `/globe`. */
export const dynamic = "force-static";

/**
 * The three plane cabins, where a visitor chooses a seat: a finished page of its own in `public/journey/seats`. Links to
 * `/seats` therefore load a new page instead of changing the one on screen. Without its files the page that explains the product stands in for it.
 */
export function GET(): Response {
  const page = seatPage();
  if (page === null) redirect("/how-it-works");
  return new Response(page, { headers: { "content-type": "text/html; charset=utf-8" } });
}
