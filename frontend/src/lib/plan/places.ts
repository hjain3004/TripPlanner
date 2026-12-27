import type { PlaceOption } from "@/lib/api";

const clean = (text: string) => text.trim().toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

/** Places without an airport code of their own. The server's code for them is ours, so it is never shown. */
const NO_AIRPORT_CODE = new Set(["XCO", "XIN"]);

/** What else people call a place, or the towns it covers. */
const ALSO: Partial<Record<string, readonly string[]>> = {
  VIE: ["Wien"],
  MIL: ["Milano"],
  XCO: ["Como", "Bellagio", "Varenna", "Menaggio", "Lago di Como"],
  XIN: ["Switzerland", "Swiss Alps", "Jungfrau", "Lauterbrunnen", "Grindelwald", "Wengen", "Mürren"],
};
const alsoCalled = (place: PlaceOption) => ALSO[place.code] ?? [];

/** The one place a visitor clearly means: its name, its code, or one of its airports. */
export function exactPlace(options: PlaceOption[], text: string): PlaceOption | null {
  const wanted = clean(text);
  if (!wanted) return null;
  return options.find((place) =>
    [place.name, place.code, ...place.airports, ...alsoCalled(place), placeLabel(place)].some((known) => clean(known) === wanted),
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
    clean(place.name).includes(wanted) || alsoCalled(place).some((name) => clean(name).startsWith(wanted)) || [place.code, ...place.airports].some((code) => clean(code).startsWith(wanted)),
  );
}

export function placeLabel(place: PlaceOption): string {
  return NO_AIRPORT_CODE.has(place.code) ? place.name : `${place.name} (${place.code})`;
}

const COUNTRIES = new Intl.DisplayNames(["en"], { type: "region" });

/** The country a place is in, unless its name says so already. */
export function placeCountry(place: PlaceOption): string | null {
  const country = place.country_code ? COUNTRIES.of(place.country_code) : null;
  return country && country !== place.name ? country : null;
}

/** A place's name for a code the server sent, or the code when we do not know it. */
export function placeName(options: PlaceOption[], code: string | null | undefined): string {
  return options.find((place) => place.code === code)?.name ?? code ?? "";
}
