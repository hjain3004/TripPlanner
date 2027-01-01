import type { PlaceOption } from "@/lib/api";

const clean = (text: string) => text.trim().toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

/** Two places without an airport code of their own. The server's code for them is ours, so it is never shown. */
const NO_AIRPORT_CODE = new Set(["XCO", "XIN"]);

/** A code people know from a ticket, such as KIX. Any other code is a map id, which says nothing to anybody. */
export const isAirportCode = (code: string) => /^[A-Z]{3}$/.test(code) && !NO_AIRPORT_CODE.has(code);

/** A code the server gives a place, rather than a name somebody typed. */
export const isPlaceCode = (text: string) => /^([A-Z]{3}|[GQ]\d{1,12})$/.test(text);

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
  if (isAirportCode(place.code)) return `${place.name} (${place.code})`;
  const country = NO_AIRPORT_CODE.has(place.code) ? null : placeCountry(place);
  return country ? `${place.name}, ${country}` : place.name;
}

const COUNTRIES = new Intl.DisplayNames(["en"], { type: "region" });

/** The country a place is in, unless its name says so already. */
export function placeCountry(place: PlaceOption): string | null {
  const country = place.country_code ? COUNTRIES.of(place.country_code) : null;
  return country && country !== place.name ? country : null;
}

/** "West Bengal, India": what tells two places of one name apart. */
export function placeWhere(place: PlaceOption): string {
  const state = place.state_name && place.state_name !== place.name ? place.state_name : null;
  return [state, placeCountry(place)].filter(Boolean).join(", ");
}

/** A place's name for a code the server sent. An airport code we do not know is shown; a map id never is. */
export function placeName(options: PlaceOption[], code: string | null | undefined): string {
  return options.find((place) => place.code === code)?.name ?? (code && !/^[A-Z]\d+$/.test(code) ? code : code ? "a place we could not look up" : "");
}
