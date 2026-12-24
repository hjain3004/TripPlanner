/** The airports the advisor has award charts for, and how people write them. The first name is the one shown. */
const AIRPORTS: Record<string, readonly string[]> = {
  DEL: ["Delhi", "New Delhi"], BOM: ["Mumbai", "Bombay"], BLR: ["Bengaluru", "Bangalore"],
  SIN: ["Singapore"], DXB: ["Dubai"], LHR: ["London Heathrow", "London", "Heathrow"], CDG: ["Paris"],
  JFK: ["New York JFK", "New York"], EWR: ["New York Newark", "Newark"], AMS: ["Amsterdam"], ATH: ["Athens"],
  ATL: ["Atlanta"], AUH: ["Abu Dhabi"], BKK: ["Bangkok"], BOS: ["Boston"], DFW: ["Dallas"], DOH: ["Doha"],
  FRA: ["Frankfurt"], HAN: ["Hanoi"], HEL: ["Helsinki"], HKG: ["Hong Kong"], HND: ["Tokyo Haneda", "Haneda"],
  IAD: ["Washington"], ICN: ["Seoul"], IST: ["Istanbul"], KUL: ["Kuala Lumpur"], LAX: ["Los Angeles"],
  MAD: ["Madrid"], MAN: ["Manchester"], MCO: ["Orlando"], MIA: ["Miami"], MXP: ["Milan"],
  NRT: ["Tokyo Narita", "Tokyo", "Narita"], ORD: ["Chicago"], SFO: ["San Francisco"], SGN: ["Ho Chi Minh City", "Saigon"],
  SYD: ["Sydney"], YVR: ["Vancouver"], YYZ: ["Toronto"],
};

export type Route = { origin: string; destination: string };

export function airportName(code: string): string {
  return AIRPORTS[code]?.[0] ?? code;
}

export const AIRPORT_OPTIONS = Object.keys(AIRPORTS)
  .map((code) => ({ code, name: airportName(code) }))
  .sort((a, b) => a.name.localeCompare(b.name));

const WRITTEN = Object.entries(AIRPORTS)
  .flatMap(([code, names]) => names.map((name) => ({ code, name })))
  .sort((a, b) => b.name.length - a.name.length);

/** The advisor reads airport codes, not city names, so "Delhi to London" is sent as "DEL to LHR". */
export function withAirportCodes(question: string): string {
  return WRITTEN.reduce((text, { code, name }) => text.replace(new RegExp(`\\b${name}\\b`, "gi"), code), question);
}

/**
 * The two places a question names. The server fills in a route of its own when a question has none,
 * so an answer about a flight is shown only when the visitor really asked about one.
 */
export function routeIn(question: string): Route | null {
  const text = withAirportCodes(question);
  const pair = /\b([a-z]{3})\s*(?:to|->|-)\s*([a-z]{3})\b/gi;
  for (const [, from = "", to = ""] of text.matchAll(pair)) {
    const [origin, destination] = [from.toUpperCase(), to.toUpperCase()];
    if (origin in AIRPORTS && destination in AIRPORTS && origin !== destination) return { origin, destination };
  }
  const codes = [...new Set(text.match(/\b[A-Z]{3}\b/g)?.filter((code) => code in AIRPORTS))];
  const [first, second] = codes;
  if (!first || !second) return null;
  const from = /\bfrom\s+([A-Z]{3})\b/i.exec(text)?.[1]?.toUpperCase();
  return from === second ? { origin: second, destination: first } : { origin: first, destination: second };
}
