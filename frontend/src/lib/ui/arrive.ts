/** One screen of a page has given way to the next: show it from its top, menu included, and read its heading first. */
export function arriveAt(heading: HTMLElement | null): void {
  window.scrollTo({ top: 0, behavior: "instant" });
  heading?.focus({ preventScroll: true });
}
