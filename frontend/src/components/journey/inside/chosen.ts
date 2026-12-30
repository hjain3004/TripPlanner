import { useSyncExternalStore } from "react";
import { ROOMS, toggled, type Room } from "./rooms";

const KEY = "tripwise.rooms";
const NONE: readonly string[] = [];
let chosen: readonly string[] | null = null;
const listeners = new Set<() => void>();

function read(): readonly string[] {
  if (chosen) return chosen;
  try {
    const kept: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? "[]");
    chosen = Array.isArray(kept) ? ROOMS.filter(({ id }) => kept.includes(id)).map(({ id }) => id) : NONE;
  } catch {
    chosen = NONE; // storage is blocked or holds something else
  }
  return chosen;
}

const subscribe = (notify: () => void) => { listeners.add(notify); return () => { listeners.delete(notify); }; };

/** The rooms in the visitor's trip. They stay while the browser tab is open, from city to city and to the planner. */
export const useChosen = () => useSyncExternalStore(subscribe, read, () => NONE);

export function toggleRoom(room: Room): void {
  chosen = toggled(read(), room);
  try { sessionStorage.setItem(KEY, JSON.stringify(chosen)); } catch { /* it still counts until the page is closed */ }
  listeners.forEach((notify) => notify());
}
