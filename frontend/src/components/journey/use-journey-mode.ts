import { useSyncExternalStore } from "react";
import { PORTRAIT_UP_TO, type FilmCutName } from "./shot-film";

const QUERY = "(prefers-reduced-motion: reduce)";
const subscribe = (notify: () => void) => {
  const media = window.matchMedia(QUERY);
  media.addEventListener("change", notify);
  return () => media.removeEventListener("change", notify);
};

export const useReducedMotion = () =>
  useSyncExternalStore(subscribe, () => window.matchMedia(QUERY).matches, () => false);

export const isTouchDevice = () => window.matchMedia("(max-width: 820px), (pointer: coarse)").matches;

/** `?hold` keeps the 3D running on machines without a graphics card. Development only. */
export const isHeld = () => process.env.NODE_ENV === "development" && new URLSearchParams(location.search).has("hold");

type Connection = { saveData?: boolean; effectiveType?: string };

/** Tall windows get the portrait film. Other touch devices, data saver and very slow connections get the light one. */
const pickCut = (): FilmCutName => {
  if (innerWidth / innerHeight <= PORTRAIT_UP_TO) return "portrait";
  const connection = (navigator as Navigator & { connection?: Connection }).connection;
  const slow = Boolean(connection?.saveData) || (connection?.effectiveType ?? "4g") !== "4g"; // not `downlink`: it reads low on fast lines
  return isTouchDevice() || slow ? "light" : "full";
};

// The connection estimate changes, so a cut is kept until the window changes between tall and wide.
let current: FilmCutName | null = null;
const filmCut = (): FilmCutName => {
  const next = pickCut();
  if (current === null || (current === "portrait") !== (next === "portrait")) current = next;
  return current;
};
const onResize = (notify: () => void) => {
  window.addEventListener("resize", notify);
  return () => window.removeEventListener("resize", notify);
};

export const useFilmCut = () => useSyncExternalStore<FilmCutName | null>(onResize, filmCut, () => null);
