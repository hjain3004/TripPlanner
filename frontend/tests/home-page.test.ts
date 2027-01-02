import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { DAYS, HOME, dayAt, folderOf, titleAt } from "../src/components/journey/day/days";
import { cabinFilesExist } from "../src/components/journey/opening/films-on-disk";
import { seatPage } from "../src/components/journey/seat-page";

describe("the first page", () => {
  it("is the plane window over its city, and every city keeps an address of its own", () => {
    expect(dayAt("/")?.id).toBe(HOME.id);
    for (const day of DAYS) expect(dayAt(folderOf(day.id))).toBe(day);
    expect(dayAt("/plan")).toBeUndefined();
    const day = dayAt("/");
    if (!day) throw new Error("no first city");
    expect(titleAt("/", day)).toBe("Cardinerary | Where to next?");
    expect(titleAt(folderOf(day.id), day)).toBe("London in one day | Cardinerary");
  });

  it("is left to the page that explains the product until every film is there", () => {
    const folder = mkdtempSync(join(tmpdir(), "cabin-"));
    const put = (file: string) => { mkdirSync(join(folder, file, ".."), { recursive: true }); writeFileSync(join(folder, file), ""); };
    put("journey/cabin/cabin.glb");
    DAYS.slice(1).forEach(({ id }) => put(`${folderOf(id)}/film.bin`));
    expect(cabinFilesExist(folder)).toBe(false);
    DAYS.slice(0, 1).forEach(({ id }) => put(`${folderOf(id)}/film.bin`));
    expect(cabinFilesExist(folder)).toBe(true);
    rmSync(folder, { recursive: true, force: true });
  });
});

describe("the seats page", () => {
  let folder = "";
  beforeEach(() => { folder = mkdtempSync(join(tmpdir(), "seats-")); });
  afterEach(() => rmSync(folder, { recursive: true, force: true }));
  const make = (html: string, files = ["page.js", "seats.css"]) => {
    mkdirSync(join(folder, "journey/seats/web/data"), { recursive: true });
    writeFileSync(join(folder, "journey/seats/index.html"), html);
    for (const file of files) writeFileSync(join(folder, "journey/seats", file), "");
  };

  it("is served when its files are there", () => {
    const html = '<!doctype html><base href="/journey/seats/">';
    make(html);
    expect(seatPage(folder)).toBe(html);
  });

  it("is missing when files are missing", () => {
    expect(seatPage(folder)).toBeNull();
    make('<base href="/journey/seats/">', ["page.js"]);
    expect(seatPage(folder)).toBeNull();
  });

  it("never serves a copy whose files would be looked for in the wrong folder", () => {
    make("<!doctype html>");
    expect(seatPage(folder)).toBeNull();
  });
});
