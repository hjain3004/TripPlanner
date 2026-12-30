import { existsSync } from "node:fs";
import { join } from "node:path";
import { DAYS, folderOf } from "../day/days";
import { EXPLORE, OPENINGS } from "./openings";

/**
 * Whether this copy of the site has what the globe on `/globe` needs. Films and pictures are not in git, so a fresh clone
 * or an image built from one has none. Server only; read while the page is built.
 */
export function openingFilesExist(publicFolder = join(/* turbopackIgnore: true */ process.cwd(), "public")): boolean {
  const films = OPENINGS.filter(({ id }) => EXPLORE.ids.includes(id)).flatMap(({ cuts }) => Object.values(cuts ?? {}).map(({ film }) => film.src));
  return ["/journey/globe/orbit.webp", ...films].every((file) => existsSync(join(/* turbopackIgnore: true */ publicFolder, file)));
}

/** The same for the plane window on `/`: the cabin, and the film of every city in its list. */
export function cabinFilesExist(publicFolder = join(/* turbopackIgnore: true */ process.cwd(), "public")): boolean {
  return ["/journey/cabin/cabin.glb", ...DAYS.map(({ id }) => `${folderOf(id)}/film.bin`)].every((file) => existsSync(join(/* turbopackIgnore: true */ publicFolder, file)));
}
