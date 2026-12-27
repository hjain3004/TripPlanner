// Makes the page scenes from the opening films' stills: two sizes each, and a tiny blurred stand-in that ships in the code.
// The stills are not in git, so neither are the results; pages fall back to the drawn covers without them.
// Usage: node scripts/build-scenes.mjs [folder with extra pictures]
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import sharp from "sharp";

const JOURNEY = join(process.cwd(), "public/journey");
const extra = process.argv[2];
const SCENES = {
  marina: join(JOURNEY, "singapore/near.webp"),
  sunrise: join(JOURNEY, "singapore-sunrise/last-full.webp"),
  supertrees: join(JOURNEY, "singapore/end.webp"),
  manhattan: join(JOURNEY, "new-york/poster-full.webp"),
  bridge: join(JOURNEY, "san-francisco-b/last-full.webp"),
  fuji: join(JOURNEY, "fuji-rise/poster-full.webp"),
  lake: join(JOURNEY, "kawaguchiko/still-2560.webp"),
  tearoom: join(JOURNEY, "shot/tea-room.webp"),
  // City photographs go in public/journey/cities, which git ignores with the rest of the stills.
  // Adobe Stock: Mumbai 289989105, Dubai 258267176, London 201089250, Paris 169570587.
  mumbai: join(JOURNEY, "cities/mumbai.jpg"),
  dubai: join(JOURNEY, "cities/dubai.jpg"),
  london: join(JOURNEY, "cities/london.jpg"),
  paris: join(JOURNEY, "cities/paris.jpg"),
  vienna: join(JOURNEY, "vienna/last-full.webp"),
  milan: join(JOURNEY, "milan/last-full.webp"),
  como: join(JOURNEY, "lake-como/last-full.webp"),
  alps: join(JOURNEY, "lauterbrunnen/poster-full.webp"),
  ...(extra ? { train: join(extra, "Looking_through_train_window_ea5a14e7_2K.jpg"), dinner: join(extra, "firefly-assets/02-tokyo-dinner.png") } : {}),
};
/** The share of the picture to keep, from the left: moves the Sea Link's towers clear of the form. */
const KEEP = { mumbai: 0.77 };
const OUT = join(process.cwd(), "src/lib/scenes/stand-ins.ts");
mkdirSync(join(JOURNEY, "scenes"), { recursive: true });
// Pictures not given this time keep the stand-in they have.
const stand = existsSync(OUT) ? JSON.parse(/= (\{[\s\S]*\}) as const/.exec(readFileSync(OUT, "utf8"))[1]) : {};
for (const [name, file] of Object.entries(SCENES)) {
  if (!existsSync(file)) { console.warn(`skipped ${name}: ${file} is missing`); continue; }
  const { width: full, height } = await sharp(file).metadata();
  const picture = KEEP[name] ? await sharp(file).extract({ left: 0, top: 0, width: Math.round(full * KEEP[name]), height }).toBuffer() : file;
  for (const [width, quality] of [[1920, 78], [800, 72]]) await sharp(picture).resize({ width }).webp({ quality, effort: 6 }).toFile(join(JOURNEY, `scenes/${name}-${width}.webp`));
  stand[name] = `data:image/webp;base64,${(await sharp(picture).resize({ width: 24 }).webp({ quality: 40 }).toBuffer()).toString("base64")}`;
}
writeFileSync(OUT, `/** Made by scripts/build-scenes.mjs: a 24-pixel picture shown, blurred, until the real one arrives. */\nexport const STAND_INS = ${JSON.stringify(stand, null, 2)} as const;\n`);
