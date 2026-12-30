/** How soon after the first press a second one still belongs to it. */
const SAME_PRESS_MS = 500;

/** A lock that is set at once, before the page has drawn that something is under way. */
export function singleFlight() {
  let held = false;
  return {
    take(): boolean {
      if (held) return false;
      held = true;
      return true;
    },
    release(): void { held = false; },
  };
}

/** True when a press comes so soon after `openedAt` that it is the second half of a double click. */
export function pressedTwice(openedAt: number | null, now: number): boolean {
  return openedAt !== null && now - openedAt < SAME_PRESS_MS;
}
