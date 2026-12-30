import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

/** The seat page's HTML, or null when this copy of the site has no files for it (they are not in git). Server only. */
export function seatPage(publicFolder = join(/* turbopackIgnore: true */ process.cwd(), "public")): string | null {
  const folder = join(/* turbopackIgnore: true */ publicFolder, "journey/seats");
  const has = (file: string) => existsSync(join(/* turbopackIgnore: true */ folder, file));
  if (!["index.html", "page.js", "seats.css", "web/data"].every(has)) return null;
  const html = readFileSync(join(/* turbopackIgnore: true */ folder, "index.html"), "utf8");
  // Its files are named from its own folder, so without the base nothing would load from another address.
  return html.includes('<base href="/journey/seats/">') ? html : null;
}
