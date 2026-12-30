import type { Look } from "../day/look";

/** A room or a place the visitor can go into from the flight over a city. Everything is our own drawing. */
export type Room = {
  id: string;
  /** The city of `DAYS` it belongs to. */
  city: string;
  /** Somewhere to sleep, or somewhere to go. A trip has one bed in each city. */
  kind: "stay" | "see";
  /** The hotel or the place, and which room of it. */
  place: string;
  name: string;
  line: string;
  /** How it can be paid for, only as far as we know it. */
  pay?: string;
  alt: string;
  look: Look;
  /** No hotel or sight stands behind it: an invented place, or a public one such as a park. */
  own?: "invented" | "public";
  /** What it says about the visitor, in the words of the planner. */
  likes?: string;
};

/** All wide pictures were drawn with the same lens: 100 degrees to each side, and from 38 below the camera's view to 45 above the horizon. */
const look = (pitch: number, ends?: Look["ends"]): Look => ({ lens: 17, pitch, sides: 100, down: pitch - 38, up: 45, ...(ends && { ends }) });
const ACCOR = "Accor points can pay for nights here.";
const SANDS = "The hotel has its own points. TripWise looks for your best card to pay with.";

export const ROOMS: readonly Room[] = [
  { id: "classic", city: "singapore", kind: "stay", place: "Marina Bay Sands", name: "Classic room", line: "A big bed, a desk, and the bay at the window.", pay: SANDS, look: look(-4),
    alt: "A hotel room with a large bed and a desk. The window looks over a bay with tall buildings." },
  { id: "club", city: "singapore", kind: "stay", place: "Marina Bay Sands", name: "Club room", line: "A bath by the window, above the gardens.", pay: SANDS, look: look(-7),
    alt: "A hotel room with a blue sofa, a large bed and a bath in front of a window over gardens with glass domes." },
  { id: "suite", city: "singapore", kind: "stay", place: "Marina Bay Sands", name: "Corner suite", line: "A living room and a dining table, with the bay on two sides.", pay: SANDS, look: look(-7),
    alt: "The living room of a corner suite with a round sofa, green chairs and a dining table. The windows look over the bay." },
  { id: "raffles", city: "singapore", kind: "stay", place: "Raffles Singapore", name: "Garden suite", line: "Tall doors open to a verandah and palm trees.", pay: ACCOR, look: look(-4),
    alt: "A colonial hotel suite with a ceiling fan and a bed. Three arched doors open to a verandah over a garden." },
  { id: "pool", city: "singapore", kind: "see", place: "Marina Bay Sands", name: "The rooftop pool", line: "The water ends where the city begins. Only hotel guests can swim here.", look: look(-8, { left: 65, right: 75, up: 35 }),
    alt: "A rooftop pool without a visible edge, loungers under a parasol, and the skyline of Singapore behind." },
  { id: "dinner", city: "singapore", kind: "see", place: "Marina Bay", name: "Dinner over the bay", line: "White tablecloths, small lamps, and the lights of the city.", likes: "food", own: "invented", look: look(-7),
    alt: "A dark restaurant with red chairs and small lamps on white tables. The city lights shine behind the glass." },
  { id: "savoy", city: "london", kind: "stay", place: "The Savoy", name: "River room", line: "The Thames at the foot of the bed.", pay: ACCOR, look: look(-6),
    alt: "A hotel bedroom in grey and teal. The wide window looks over the Thames to the London Eye and Big Ben." },
  { id: "eye", city: "london", kind: "see", place: "London Eye", name: "Inside the capsule", line: "Big Ben, seen from above. One turn takes about 30 minutes.", likes: "landmark", look: look(-10, { left: 67, right: 66, up: 45 }),
    alt: "The view from a glass capsule of the London Eye over the Thames, Westminster Bridge and the Houses of Parliament." },
  { id: "inn", city: "japan", kind: "stay", place: "An inn facing Mount Fuji", name: "Tatami room", line: "Straw mats, low tables, and the mountain in the window.", pay: "We found no points to use here. TripWise looks for your best card to pay with.", own: "invented", look: look(-7),
    alt: "A Japanese room with tatami mats, a low red table and a futon. Mount Fuji stands in the window." },
  { id: "bath", city: "japan", kind: "see", place: "An inn facing Mount Fuji", name: "The outdoor bath", line: "Hot water in a cedar tub, high above the valley.", likes: "nature", own: "invented", look: look(-10, { left: 100, right: 67, up: 32 }),
    alt: "A wooden outdoor bath on a terrace. Mount Fuji rises behind the town in the valley." },
  { id: "izakaya", city: "japan", kind: "see", place: "Lantern street", name: "A seat at the counter", line: "A small restaurant, open to the lights of the street.", likes: "food", own: "invented", look: look(-6),
    alt: "A small wooden restaurant at night. Through the open door, lanterns hang along the street." },
  { id: "plaza", city: "new-york", kind: "stay", place: "The Plaza", name: "Park room", line: "Central Park, right outside the window.", pay: "Accor points may work here. Check with Accor before you count on them.", look: look(-6),
    alt: "A hotel bedroom in cream and berry red. The window looks over the trees of Central Park." },
  { id: "empire", city: "new-york", kind: "see", place: "Empire State Building", name: "The viewing deck", line: "All of Midtown below, and the park to the north.", likes: "landmark", look: look(-10, { left: 100, right: 73, up: 35 }),
    alt: "An open viewing deck with coin binoculars, high above the towers of Manhattan." },
  { id: "central-park", city: "new-york", kind: "see", place: "Central Park", name: "A rowing boat on the lake", line: "Quiet water, a small bridge, and towers behind the trees.", likes: "nature", own: "public", look: look(-5, { left: 68, right: 69, up: 43 }),
    alt: "The view from a wooden rowing boat on a lake. A white bridge and trees stand in front of tall towers." },
  { id: "sail", city: "dubai", kind: "stay", place: "Burj Al Arab", name: "Suite above the sea", line: "A round bed, and the Palm out in the water.", pay: "It uses its own points, Jumeirah One. TripWise doesn't know them yet.", look: look(-7),
    alt: "A hotel suite with a round bed and a red headboard. The window looks over the sea to Palm Jumeirah." },
  { id: "khalifa", city: "dubai", kind: "see", place: "Burj Khalifa", name: "The viewing deck", line: "The fountain and the whole city, far below your feet.", likes: "landmark", look: look(-27, { left: 65, right: 100, up: 39 }),
    alt: "The view straight down from a glass deck over the fountain, the towers of Dubai and the coast." },
];

export const roomFolder = (id: string) => `/journey/rooms/${id}`;
export const roomsIn = (city: string): readonly Room[] => ROOMS.filter((room) => room.city === city);
/** The rooms with these names, in the order of the list. Unknown names are left out. */
export const roomsOf = (ids: readonly string[]): readonly Room[] => ROOMS.filter(({ id }) => ids.includes(id));
/** "Marina Bay Sands, Club room" */
export const titleOf = ({ place, name }: Room) => `${place}, ${name.charAt(0).toLowerCase()}${name.slice(1)}`;

/** Honest about what is shown, and about who has nothing to do with it. */
export function creditOf({ own, place }: Room): string {
  if (own === "invented") return "Our own 3D drawing of an invented place.";
  return `Our own 3D drawing, not a photo.${own ? "" : ` TripWise is not connected to ${place}.`}`;
}

/** Puts a room in the trip, or takes it out again. A second hotel in the same city takes the place of the first. */
export function toggled(chosen: readonly string[], room: Room): readonly string[] {
  if (chosen.includes(room.id)) return chosen.filter((id) => id !== room.id);
  const others = room.kind === "see" ? chosen : chosen.filter((id) => !ROOMS.some((other) => other.id === id && other.kind === "stay" && other.city === room.city));
  return [...others, room.id];
}
