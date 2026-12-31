/** An example route through Japan: where and when, in the order of the days. It has no prices, because none are real. */
export type RouteStop = { id: string; date: string; title: string; place: string };

export const JAPAN_ROUTE: readonly RouteStop[] = [
  { id: "japan-flight", date: "2027-04-04", title: "Fly from Delhi to Tokyo", place: "Tokyo" },
  { id: "tokyo-stay", date: "2027-04-04", title: "Check in for four nights", place: "Tokyo" },
  { id: "tokyo-dining", date: "2027-04-05", title: "Dinner in Tokyo", place: "Tokyo" },
  { id: "kawaguchiko-transit", date: "2027-04-06", title: "Travel to Lake Kawaguchiko", place: "Tokyo to Kawaguchiko" },
  { id: "kawaguchiko-lakeshore", date: "2027-04-06", title: "Walk by the lakeshore", place: "Lake Kawaguchiko" },
  { id: "kawaguchiko-dining", date: "2027-04-06", title: "Dinner near the lake", place: "Lake Kawaguchiko" },
  { id: "tokyo-final-walk", date: "2027-04-07", title: "Explore Tokyo on foot", place: "Tokyo" },
  { id: "japan-return", date: "2027-04-08", title: "Return from Tokyo to Delhi", place: "Tokyo to Delhi" },
];
