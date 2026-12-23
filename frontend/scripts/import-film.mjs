#!/usr/bin/env node
/**
 * Turns an ordinary video into the film the shared opening plays, with a still for each cut.
 *
 *   node scripts/import-film.mjs ~/Downloads/clip.mov paris
 *
 * Writes film-full, film-light and film-portrait (.bin), and poster-* and last-* (.webp), to public/journey/<id>/, then prints
 * the entry for src/components/journey/opening/openings.ts. The files stay out of git. Needs ffmpeg.
 *
 *   --from 2 --to 14     use only this part, in seconds
 *   --focus 0.5          what tall windows keep: 0 is the left edge, 1 the right edge
 *   --pictures 200       more is smoother and heavier
 *   --quality 40         1 to 100; 50 is about half as heavy again
 *   --reverse            play it backwards, for a clip that flies away from its subject
 *   --zoom 1.4           push in by this much over the film, for a clip that hardly moves; 1.5 keeps a 4K video sharp
 *   --toward 0.5,0.5     the point the push-in heads for: 0,0 is the top left corner, 1,1 the bottom right
 *   --grade eq=gamma=1.1 an ffmpeg filter for the colours
 *   --replace            overwrite the film files already there
 */
import { execFile, spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, rename, rm, writeFile } from "node:fs/promises";
import { availableParallelism } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs, promisify } from "node:util";

const NAME = "TWFILM2\0";
const ASPECT = 16 / 9;
const even = (x) => Math.round(x / 2) * 2;

/** The name, how many pictures, their sizes, then the pictures. */
export function pack(pictures) {
  const head = Buffer.alloc(12 + 4 * pictures.length);
  head.write(NAME, 0, "latin1");
  head.writeUInt32LE(pictures.length, 8);
  pictures.forEach((picture, i) => head.writeUInt32LE(picture.length, 12 + 4 * i));
  return Buffer.concat([head, ...pictures]);
}

/** Sizes of the three cuts. Nothing is made larger than the video. */
export function cutsFor(width, height, focus) {
  const h = even(Math.min(1440, height, width / ASPECT)), w = even(h * ASPECT);
  const tall = even((h * 2) / 3);
  return {
    full: { width: w, height: h },
    light: { width: Math.min(w, 1440), height: even(Math.min(w, 1440) / ASPECT) },
    portrait: { width: tall, height: h, left: Math.round(Math.min(w - tall, Math.max(0, w * focus - tall / 2))) },
  };
}

/** The ffmpeg filter that pushes in evenly over `count` pictures, slow at both ends. Backwards when the film will be. */
export function pushIn(zoom, [x, y], count, backwards) {
  const played = backwards ? `(1-in/${count - 1})` : `(in/${count - 1})`, at = `min(1,max(0,${played}))`;
  const hidden = `(1-pow(${zoom},-(${at}*${at}*(3-2*${at}))))`; // the share of the width cut off
  const [left, top] = [`W*${x}*${hidden}`, `H*${y}*${hidden}`], [right, bottom] = [`W-W*${1 - x}*${hidden}`, `H-H*${1 - y}*${hidden}`];
  const corners = [left, top, right, top, left, bottom, right, bottom].map((value, i) => `${"xy"[i % 2]}${i >> 1}='${value}'`);
  return `perspective=${corners.join(":")}:interpolation=cubic:eval=frame`;
}

/** Takes every picture, every second one and so on, never an uneven mix: that would stutter. */
export function pace(frames, most) {
  const step = Math.ceil(frames / most);
  return { step, count: Math.floor(frames / step) };
}

async function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      from: { type: "string", default: "0" }, to: { type: "string" }, focus: { type: "string", default: "0.5" },
      pictures: { type: "string", default: "200" }, quality: { type: "string", default: "40" },
      zoom: { type: "string", default: "1" }, toward: { type: "string", default: "0.5,0.5" }, grade: { type: "string" },
      reverse: { type: "boolean", default: false }, replace: { type: "boolean", default: false },
    },
  });
  const [video, id] = positionals;
  if (!video || !id || !/^[a-z][a-z-]*$/.test(id)) throw new Error("Use: node scripts/import-film.mjs <video> <id>, with an id like new-york");
  const number = (name, low, high) => {
    const value = Number(values[name]);
    if (!(value >= low && value <= high)) throw new Error(`--${name} must be between ${low} and ${high}`);
    return value;
  };
  const focus = number("focus", 0, 1), quality = Math.round(number("quality", 1, 100)), most = Math.round(number("pictures", 2, 600));

  const zoom = number("zoom", 1, 3), toward = values.toward.split(",").map(Number);
  if (toward.length !== 2 || !toward.every((value) => value >= 0 && value <= 1)) throw new Error("--toward needs two numbers from 0 to 1, like 0.7,0.3");

  const { stdout } = await promisify(execFile)("ffprobe", ["-v", "error", "-select_streams", "v:0", "-print_format", "json",
    "-show_entries", "stream=width,height,avg_frame_rate,color_transfer,color_space:stream_side_data=rotation:format=duration", video]);
  const info = JSON.parse(stdout), stream = info.streams?.[0];
  if (!stream) throw new Error("No video in that file");
  if (["smpte2084", "arib-std-b67"].includes(stream.color_transfer)) throw new Error("This is an HDR video. Export it as SDR (Rec. 709) first, or the colours will be wrong.");
  const turned = Math.abs(stream.side_data_list?.find((data) => data.rotation)?.rotation ?? 0) % 180 === 90;
  const [width, height] = turned ? [stream.height, stream.width] : [stream.width, stream.height];
  const length = Number(info.format.duration), from = number("from", 0, length), to = values.to === undefined ? length : number("to", from, length);
  const [top, bottom] = stream.avg_frame_rate.split("/").map(Number), rate = top / bottom;
  const seconds = to - from, { step, count } = pace(Math.floor(seconds * rate + 0.01), most);
  if (count < 2) throw new Error("That part of the video is too short");
  const cuts = cutsFor(width, height, focus), full = cuts.full;
  if (Math.min(height, width / ASPECT) / zoom < full.height * 0.9) console.warn("Warning: the push-in enlarges the video. The end will look soft on large screens.");
  if (full.width < 1920) console.warn(`Warning: only ${full.width} x ${full.height} is left after cropping. It will look soft on large screens.`);

  const folder = join(dirname(fileURLToPath(import.meta.url)), "../public/journey", id);
  const files = Object.keys(cuts).flatMap((cut) => [`film-${cut}.bin`, `poster-${cut}.webp`, `last-${cut}.webp`]);
  // Folders of the older openings hold other files, so an existing folder is never taken over by accident.
  if (existsSync(folder) && !(values.replace && existsSync(join(folder, "film-full.bin")))) throw new Error(`${folder} already exists. Pick another id${existsSync(join(folder, "film-full.bin")) ? ", or add --replace" : ""}.`);

  const { default: sharp } = await import("sharp");
  sharp.concurrency(1); // the pictures are spread over the processor's cores below
  const matrix = !stream.color_space || stream.color_space === "unknown" ? ":in_color_matrix=bt709" : "";
  const filter = [`fps=${rate / step}`, `crop='min(iw,ih*${ASPECT})':'min(ih,iw/${ASPECT})'`,
    zoom > 1 && pushIn(zoom, toward, count, values.reverse), `scale=${full.width}:${full.height}:flags=lanczos${matrix}`, values.grade,
  ].filter(Boolean).join(",");
  const ffmpeg = spawn("ffmpeg", ["-v", "error", "-ss", String(from), "-t", String(seconds), "-i", resolve(video), "-an",
    "-vf", filter, "-frames:v", String(count), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], { stdio: ["ignore", "pipe", "inherit"] });
  const ended = new Promise((done, fail) => { ffmpeg.on("error", fail); ffmpeg.on("close", done); });
  ended.catch(() => {}); // reported below

  const films = { full: [], light: [], portrait: [] }, frame = full.width * full.height * 3;
  const working = new Set(), atOnce = Math.max(2, availableParallelism() - 2);
  const picture = (raw, name) => {
    const { width: w, height: h, left } = cuts[name];
    const image = sharp(raw, { raw: { width: full.width, height: full.height, channels: 3 } });
    return left === undefined ? image.resize(w, h) : image.extract({ left, top: 0, width: w, height: h });
  };
  let edges = [], taken = 0, held = [], size = 0;
  const encode = async (raw, i) => {
    for (const name of Object.keys(cuts)) films[name][i] = await picture(raw, name).avif({ quality, effort: 3, chromaSubsampling: "4:2:0" }).toBuffer();
    if (process.stdout.isTTY) process.stdout.write(`\r${films.portrait.filter(Boolean).length} of ${count} pictures`);
  };
  for await (const chunk of ffmpeg.stdout) {
    held.push(chunk);
    size += chunk.length;
    if (size < frame) continue;
    let bytes = Buffer.concat(held);
    while (bytes.length >= frame) {
      const raw = Buffer.from(bytes.subarray(0, frame)), i = taken++;
      bytes = bytes.subarray(frame);
      if (i === 0) edges = [raw, raw];
      else edges[1] = raw;
      const job = encode(raw, i).finally(() => working.delete(job));
      working.add(job);
      if (working.size >= atOnce) await Promise.race(working);
    }
    held = [bytes];
    size = bytes.length;
  }
  await Promise.all(working);
  if ((await ended) !== 0 || taken < 2) throw new Error("ffmpeg could not read the video");
  if (process.stdout.isTTY) process.stdout.write("\n");

  await mkdir(folder, { recursive: true });
  const written = [];
  try {
    for (const name of Object.keys(cuts)) {
      const pictures = values.reverse ? films[name].reverse() : films[name];
      const poster = await picture(values.reverse ? edges[1] : edges[0], name).webp({ quality: 86 }).toBuffer();
      const last = await picture(values.reverse ? edges[0] : edges[1], name).webp({ quality: 86 }).toBuffer();
      const film = pack(pictures);
      for (const [file, data] of [[`film-${name}.bin`, film], [`poster-${name}.webp`, poster], [`last-${name}.webp`, last]]) {
        await writeFile(join(folder, `${file}.new`), data);
        written.push(file);
      }
      console.log(`${name.padEnd(8)} ${cuts[name].width} x ${cuts[name].height}  ${(film.length / 1e6).toFixed(1)} MB`);
    }
    for (const file of files) await rename(join(folder, `${file}.new`), join(folder, file));
  } catch (error) {
    await Promise.all(written.map((file) => rm(join(folder, `${file}.new`), { force: true })));
    throw error;
  }

  console.log(`
${taken} pictures written to public/journey/${id}/

Add this to OPENINGS in src/components/journey/opening/openings.ts, then open /journey/to/${id}
(if ${id} is there already, replace its line; keep its place on the map and its card. For a new place, also run
scripts/globe-still.mjs):

  {
    id: "${id}",
    place: "Name",
    sub: "What the film shows, in a few words",
    alt: "What the film shows, for people who cannot see it.",
    lat: 0,
    lon: 0,
    cuts: importedCuts("${id}"),
    screens: ${Math.min(10, Math.max(4, Math.round(seconds * 0.5)))},
    focus: ${focus},
    end: { title: "Plan …", text: "…", action: "Plan my trip", href: "/plan" },
  },`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url))
  main().catch((error) => {
    console.error(`Not imported: ${error.message}`);
    process.exit(1);
  });
