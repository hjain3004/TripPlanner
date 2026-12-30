import { OPENINGS, type Opening } from "../opening/openings";
import type { Look } from "./look";

/** One place on the way. `at` is the second of the film where the camera rests; the last stop is the seat again. */
export type Stop = {
  time: string; name: string; line: string; at: number;
  /** The sight stands at the bottom left, so the words go beside it. */
  aside?: true;
  /** Set when `look-<number of the stop>.avif` is there: the visitor can look around here. */
  look?: Look;
  /** The rooms and places of `ROOMS` that can be entered from here. */
  inside?: readonly string[];
};
export type Day = {
  id: string;
  place: string;
  /** What the first seat promises, under the name of the place. */
  promise: string;
  alt: string;
  stops: readonly Stop[];
  /** There is a motion.bin next to the film: in-between pictures are made, not faded. */
  motion?: true;
  /** Honest about what is shown. */
  credit: string;
  end: Opening["end"];
};

const endOf = (id: string): Opening["end"] => {
  const found = OPENINGS.find((opening) => opening.id === id);
  if (!found) throw new Error(`No opening ${id}`);
  return found.end;
};

/** The seconds are the cuts of `PATH` in the 3D scene of each city; the finished clips keep them. */
export const DAYS: readonly Day[] = [
  {
    id: "london",
    place: "London",
    promise: "One day from your seat. Tower Bridge at dawn, Big Ben as the lights come on.",
    alt: "A flight over London through one day: Tower Bridge at dawn, St Paul's Cathedral in the morning, the London Eye in the afternoon, Big Ben at dusk, and the city at night.",
    motion: true,
    stops: [
      { time: "Dawn", name: "Tower Bridge", line: "Opened in 1894. The road still lifts for tall boats.", at: 6, look: { lens: 32, pitch: -6.598, sides: 100, down: -38, up: 45 } },
      { time: "Morning", name: "St Paul's", line: "Christopher Wren's great dome.", at: 13, look: { lens: 32.99, pitch: -6.115, sides: 100, down: -38, up: 45 } },
      { time: "Afternoon", name: "London Eye", line: "135 metres high. One turn takes about 30 minutes.", at: 20, look: { lens: 29.01, pitch: -6.211, sides: 100, down: -38, up: 45 }, inside: ["eye"] },
      { time: "Dusk", name: "Big Ben", line: "The name of the bell. The tower is the Elizabeth Tower.", at: 25, look: { lens: 29.01, pitch: -2.339, sides: 100, down: -38, up: 45 } },
      { time: "Night", name: "Your seat", line: "", at: 30 },
    ],
    credit: "London drawn in 3D by TripWise. Building shapes © OpenStreetMap contributors.",
    end: endOf("london-live"),
  },
  {
    id: "singapore",
    place: "Singapore",
    promise: "One day from your seat. The Merlion at dawn, the Supertrees after dark.",
    alt: "A flight over Marina Bay through one day: the Merlion at dawn, Marina Bay Sands in the morning, its rooftop pool in the afternoon, the Supertrees at dusk, and the bay at night.",
    motion: true,
    stops: [
      { time: "Dawn", name: "The Merlion", line: "Half lion, half fish, looking out over Marina Bay.", at: 6, aside: true, look: { lens: 28, pitch: 6.244, sides: 100, down: -38, up: 45 } },
      { time: "Morning", name: "Marina Bay Sands", line: "Three towers with one long garden on top.", at: 11, look: { lens: 27.01, pitch: 3.574, sides: 100, down: -38, up: 45 }, inside: ["classic", "club", "suite"] },
      { time: "Afternoon", name: "The rooftop pool", line: "On level 57. Only hotel guests can swim here.", at: 17, look: { lens: 25.02, pitch: -5, sides: 100, down: -38, up: 45 }, inside: ["pool", "dinner"] },
      { time: "Dusk", name: "The Supertrees", line: "Gardens by the Bay. They light up after dark.", at: 25, look: { lens: 25.02, pitch: 4.519, sides: 100, down: -38, up: 45 } },
      { time: "Night", name: "Your seat", line: "", at: 31 },
    ],
    credit: "Singapore drawn in 3D by TripWise",
    end: endOf("singapore-sunrise"),
  },
  {
    id: "japan",
    place: "Japan",
    promise: "One day from your seat. Mount Fuji at dawn, a street of lanterns at dusk.",
    alt: "A flight towards Mount Fuji through one day: the mountain at dawn, the Chureito Pagoda in the morning, a river lined with cherry blossom in the afternoon, a street of lanterns at dusk, and the valley at night.",
    motion: true,
    stops: [
      { time: "Dawn", name: "Mount Fuji", line: "3,776 metres. The highest mountain in Japan.", at: 6, look: { lens: 34, pitch: -1.509, sides: 100, down: -38, up: 45 } },
      { time: "Morning", name: "Chureito Pagoda", line: "Five storeys, with Fuji behind. Most guides count 398 steps up.", at: 12, look: { lens: 35.99, pitch: 0.359, sides: 100, down: -38, up: 45 } },
      { time: "Afternoon", name: "Cherry blossom", line: "Around Mount Fuji the trees bloom in April.", at: 20, look: { lens: 28, pitch: 4.162, sides: 100, down: -38, up: 45 } },
      { time: "Dusk", name: "Lantern light", line: "Wooden houses, paper doors, and Fuji at the end of the street.", at: 25, look: { lens: 27.01, pitch: 4.921, sides: 100, down: -38, up: 45 }, inside: ["izakaya"] },
      { time: "Night", name: "Your seat", line: "", at: 31 },
    ],
    credit: "Drawn in 3D by TripWise. The town, the river and the street are our own picture, not real places. Mount Fuji: produced using Copernicus WorldDEM-30 © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.",
    end: {
      title: "See a whole trip to Japan",
      text: "The sample trip shows how TripWise plans the days and the cards.",
      action: "Open the sample trip",
      href: "/journey/plan",
    },
  },
  {
    id: "new-york",
    place: "New York",
    promise: "One day from your seat. The Statue of Liberty at dawn, Times Square as the lights come on.",
    alt: "A flight over New York through one day: the Statue of Liberty at dawn, the walkway of the Brooklyn Bridge in the morning, the Empire State Building in the afternoon, Times Square at dusk, and Manhattan at night.",
    motion: true,
    stops: [
      { time: "Dawn", name: "Statue of Liberty", line: "93 metres from the ground to the tip of the torch.", at: 6, aside: true, look: { lens: 28, pitch: 6.912, sides: 100, down: -38, up: 45 } },
      { time: "Morning", name: "Brooklyn Bridge", line: "Opened in 1883. People walk above the cars.", at: 14, look: { lens: 27.06, pitch: 7.18, sides: 100, down: -38, up: 45 } },
      { time: "Afternoon", name: "Empire State Building", line: "102 floors, opened in 1931.", at: 22, look: { lens: 28, pitch: -8.016, sides: 100, down: -38, up: 45 }, inside: ["empire"] },
      { time: "Dusk", name: "Times Square", line: "Named in 1904 after the newspaper The New York Times.", at: 27, look: { lens: 26.01, pitch: -2.64, sides: 100, down: -38, up: 45 } },
      { time: "Night", name: "Your seat", line: "", at: 33 },
    ],
    credit: "New York drawn in 3D by TripWise. The sights stand closer together here than they really do.",
    end: endOf("new-york"),
  },
  {
    id: "dubai",
    place: "Dubai",
    promise: "One day from your seat. The Palm at dawn, the Burj Khalifa as the lights come on.",
    alt: "A flight over Dubai through one day: Palm Jumeirah at dawn, the sail-shaped Burj Al Arab in the morning, the golden Dubai Frame in the afternoon, the Burj Khalifa and its fountain at dusk, and the city at night.",
    motion: true,
    stops: [
      { time: "Dawn", name: "Palm Jumeirah", line: "An island shaped like a palm tree, built from sand and rock.", at: 6, look: { lens: 24.5, pitch: -18.89, sides: 100, down: -38, up: 45 } },
      { time: "Morning", name: "Burj Al Arab", line: "A hotel like a sail, 321 metres high, on its own island.", at: 14, look: { lens: 22.01, pitch: 10.56, sides: 100, down: -38, up: 45 }, inside: ["sail"] },
      { time: "Afternoon", name: "Dubai Frame", line: "150 metres high. Old Dubai on one side, new Dubai on the other.", at: 24, look: { lens: 24, pitch: 6.088, sides: 100, down: -38, up: 45 } },
      { time: "Dusk", name: "Burj Khalifa", line: "828 metres. The tallest building in the world.", at: 29, look: { lens: 20.01, pitch: 13.99, sides: 100, down: -38, up: 45 }, inside: ["khalifa"] },
      { time: "Night", name: "Your seat", line: "", at: 35 },
    ],
    credit: "Dubai drawn in 3D by TripWise. The Palm is smaller and the sights stand closer together here than they really do.",
    end: endOf("dubai"),
  },
];

export const lengthOf = ({ stops }: Day): number => stops[stops.length - 1]?.at ?? 0;
export const folderOf = (id: string) => `/journey/day/${id}`;

/** The first page of the site is the plane window over this city. */
export const HOME = { id: "london", href: "/", title: "TripWise | Where to next?" };
/** The day an address shows, or undefined when it is not the address of a day. */
export const dayAt = (path: string | null): Day | undefined => DAYS.find(({ id }) => (path === HOME.href ? id === HOME.id : folderOf(id) === path));
export const titleAt = (path: string | null, { place }: Day): string => (path === HOME.href ? HOME.title : `${place} in one day | TripWise`);
