import { STAND_INS } from "./stand-ins";

/**
 * The places the opening films show, as still pictures for every other page (scripts/build-scenes.mjs).
 * They are not in git, so each one names the drawn cover that stands in for it.
 */
export type SceneName = keyof typeof STAND_INS | "mumbai" | "dubai" | "london" | "paris" | "vienna" | "milan" | "como" | "alps";

interface Scene {
  /** What must stay in the picture when it is cropped. */
  focus: string;
  drawn: string;
}

export const SCENES: Record<SceneName, Scene> = {
  marina: { focus: "60% 55%", drawn: "sin" },
  sunrise: { focus: "50% 30%", drawn: "sin" },
  supertrees: { focus: "50% 40%", drawn: "sin" },
  manhattan: { focus: "45% 40%", drawn: "nyc" },
  bridge: { focus: "68% 45%", drawn: "sfo" },
  fuji: { focus: "62% 45%", drawn: "tyo" },
  lake: { focus: "70% 35%", drawn: "tyo" },
  tearoom: { focus: "50% 45%", drawn: "tyo" },
  dinner: { focus: "50% 55%", drawn: "hkg" },
  train: { focus: "50% 50%", drawn: "lon" },
  mumbai: { focus: "60% 50%", drawn: "bom" },
  dubai: { focus: "68% 45%", drawn: "dxb" },
  london: { focus: "70% 50%", drawn: "lon" },
  paris: { focus: "65% 45%", drawn: "par" },
  vienna: { focus: "28% 45%", drawn: "par" },
  milan: { focus: "50% 45%", drawn: "par" },
  como: { focus: "76% 50%", drawn: "sfo" },
  alps: { focus: "38% 35%", drawn: "sfo" },
};

/** Each city's own picture. */
const CITY_SCENE: Partial<Record<string, SceneName>> = { sin: "marina", nyc: "manhattan", bom: "mumbai", dxb: "dubai", lon: "london", par: "paris" };
const stand: Partial<Record<string, string>> = STAND_INS;

/** The photograph for a view, or null while the build script has not been given one: then the drawn streets show. */
export function sceneFor(view: string): SceneName | null {
  const scene = CITY_SCENE[view] ?? (view in SCENES ? (view as SceneName) : null);
  return scene && stand[scene] ? scene : null;
}

export const standIn = (scene: SceneName): string => stand[scene] ?? "";

/**
 * The cities the planner knows. Those we have a picture of show it; the others show their real
 * streets at dusk (see public/img/covers/MANIFEST.md).
 */
const VIEWS = { SIN: "sin", BOM: "bom", DXB: "dxb", NYC: "nyc", LON: "lon", PAR: "par", VIE: "vienna", MIL: "milan", XCO: "como", XIN: "alps", G1850147: "tyo", G1819729: "hkg", G5391959: "sfo" } as const;

export function coverFor(place: string | null | undefined, plain: SceneName = "lake"): string {
  return VIEWS[(place ?? "").toUpperCase() as keyof typeof VIEWS] ?? plain;
}

/** Whether we have a picture of this city itself, rather than falling back to another view. */
export function hasOwnCover(place: string | null | undefined): boolean {
  return (place ?? "").toUpperCase() in VIEWS;
}
