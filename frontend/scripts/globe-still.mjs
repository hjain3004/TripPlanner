#!/usr/bin/env node
/**
 * Takes the first still of an opening's globe from the page itself, so the live globe can replace it unseen.
 *
 *   npx next dev -p 3200, then in another window:  node scripts/globe-still.mjs 3200 paris vienna
 *
 * Writes public/journey/globe/from-<id>.webp. It never overwrites one. The files stay out of git.
 */
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import sharp from "sharp";

const [port, ...ids] = process.argv.slice(2);
const folder = join(dirname(fileURLToPath(import.meta.url)), "../public/journey/globe");

async function take(browser, id) {
  const file = join(folder, `from-${id}.webp`);
  if (existsSync(file)) return console.log(`from-${id}.webp is there already`);
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 2 });
  // The globe starts to sway after 2.5 seconds, so the page's clock runs slowly.
  await page.addInitScript(() => {
    const now = performance.now.bind(performance), start = now();
    performance.now = () => start + (now() - start) / 1000;
  });
  const address = `http://localhost:${port}/journey/to/${id}`;
  let answer = await page.goto(address);
  if (answer?.status() === 404) answer = await page.goto(address); // the server notices a new place only at the second visit
  if (!answer?.ok()) throw new Error(`${address} answered ${answer?.status()}`);
  await page.waitForSelector('[data-live="true"]');
  await page.addStyleTag({ content: "section > div > *:not([class*=canvas]), nextjs-portal { visibility: hidden !important }" });
  await page.waitForTimeout(500);
  const { width, height, size } = await sharp(await page.screenshot()).webp({ quality: 82 }).toFile(file);
  console.log(`from-${id}.webp  ${width} x ${height}  ${(size / 1e6).toFixed(2)} MB`);
  await page.close();
}

const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });
for (let i = 0; i < ids.length; i += 2) await Promise.all(ids.slice(i, i + 2).map((id) => take(browser, id)));
await browser.close();
