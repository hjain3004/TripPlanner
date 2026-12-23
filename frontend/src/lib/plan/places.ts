import type { PlaceOption } from "@/lib/api";

const clean = (text: string) => text.trim().toLowerCase();

/** The one place a visitor clearly means: its name, its code, or one of its airports. */
export function exactPlace(options: PlaceOption[], text: string): PlaceOption | null {
  const wanted = clean(text);
  if (!wanted) return null;
  return options.find((place) =>
    [place.name, place.code, ...place.airports, placeLabel(place)].some((known) => clean(known) === wanted),
  ) ?? null;
}

/** The destination a link such as `/plan?quick=1&to=SIN` asks for, if planning can use it. Anything else is ignored. */
export function linkedDestination(destinations: PlaceOption[], asked: string | null): string {
  const place = exactPlace(destinations, asked ?? "");
  return place?.available ? place.code : "";
}

export function matchingPlaces(options: PlaceOption[], text: string): PlaceOption[] {
  const wanted = clean(text);
  if (!wanted) return options;
  const exact = exactPlace(options, text);
  if (exact) return [exact];
  return options.filter((place) =>
    clean(place.name).includes(wanted) || [place.code, ...place.airports].some((code) => clean(code).startsWith(wanted)),
  );
}

export function placeLabel(place: PlaceOption): string {
  return `${place.name} (${place.code})`;
}

/** A place's name for a code the server sent, or the code when we do not know it. */
export function placeName(options: PlaceOption[], code: string | null | undefined): string {
  return options.find((place) => place.code === code)?.name ?? code ?? "";
}
