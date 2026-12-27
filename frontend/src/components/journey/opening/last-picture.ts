import type { FilmCutName } from "../shot-film";
import { cover, focusAt } from "./opening-path";
import type { Opening } from "./openings";

/** Long enough for a slow page to open. The picture lies behind every page, so nobody sees it if the visitor went elsewhere. */
const KEEP_MS = 15_000;
let held: HTMLElement | null = null;

/** The film's last picture, placed to show the same part of it as the film did. Null when the opening has none. */
export function lastPicture({ cuts, focus }: Opening, cutName: FilmCutName) {
  const cut = cuts?.[cutName] ?? cuts?.full;
  if (!cut?.last) return null;
  const { left, width } = cover(window.innerWidth / window.innerHeight, cutName === "portrait" ? 2 / 3 : 16 / 9, focusAt(cut.focus ?? focus, 1));
  return { src: cut.last, objectPosition: `${width < 1 ? (100 * left) / (1 - width) : 50}% 50%` };
}

/** Leaves the picture behind the page while the next one opens, which would otherwise start blank. */
export function holdLastPicture(picture: ReturnType<typeof lastPicture>): void {
  releaseLastPicture();
  if (!picture) return;
  const image = new Image(), mine = image;
  Object.assign(image, { src: picture.src, alt: "", decoding: "sync" });
  image.setAttribute("aria-hidden", "true");
  Object.assign(image.style, { position: "fixed", zIndex: "-1", inset: "0", width: "100%", height: "100%", objectFit: "cover", objectPosition: picture.objectPosition, pointerEvents: "none" });
  document.body.append(image);
  held = image;
  setTimeout(() => { if (held === mine) releaseLastPicture(); }, KEEP_MS);
}

export function releaseLastPicture(): void {
  held?.remove();
  held = null;
}
