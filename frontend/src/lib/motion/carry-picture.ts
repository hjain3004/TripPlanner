import type { MouseEvent } from "react";

/**
 * On a link that opens a place: its own picture becomes the next page's, growing from the card to the
 * window. Only one element may be called `place` at a time, so the page's present picture gives the name up.
 */
export function carryPicture(event: MouseEvent<HTMLElement>) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const picture = (event.currentTarget.closest("li, [data-carries]") ?? event.currentTarget).querySelector<HTMLElement>("[data-picture]");
  if (!picture) return;
  for (const other of document.querySelectorAll<HTMLElement>("[data-picture]")) other.style.viewTransitionName = "";
  for (const place of document.querySelectorAll<HTMLElement>("[data-place]")) place.style.viewTransitionName = "none";
  picture.style.viewTransitionName = "place";
}
