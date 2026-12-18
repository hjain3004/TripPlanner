import fs from "node:fs";
import path from "node:path";
import type { Locator, Page } from "@playwright/test";

export const BASE_URL = process.env.BASE_URL ?? "http://localhost:3000";

export const STAGE_TEST_IDS = {
  stage: "landing-stage",
  next: "landing-next",
  prev: "landing-prev",
  skip: "landing-skip",
  backToMap: "back-to-map",
  hotspotPrefix: "hotspot-",
  ticketPrefix: "ticket-",
} as const;

export interface ViewportSpec {
  readonly name: string;
  readonly width: number;
  readonly height: number;
}

export const CINEMATIC_VIEWPORTS: readonly ViewportSpec[] = [
  { name: "1512x982", width: 1512, height: 982 },
  { name: "1728x1117", width: 1728, height: 1117 },
] as const;

/** Repo-root reports/landing-cinematic/ directory. */
export const REPORTS_ROOT = path.resolve(__dirname, "../../../reports/landing-cinematic");

export function ensureDir(dirPath: string): string {
  fs.mkdirSync(dirPath, { recursive: true });
  return dirPath;
}

export function viewportReportDir(viewportName: string): string {
  return ensureDir(path.join(REPORTS_ROOT, viewportName));
}

export function sanitizeSlug(raw: string): string {
  const cleaned = raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return cleaned || "unknown";
}

export interface StageState {
  chapter: string;
  moving: boolean;
}

export function stageLocator(page: Page): Locator {
  return page.getByTestId(STAGE_TEST_IDS.stage);
}

export async function readStageState(page: Page): Promise<StageState> {
  const stage = stageLocator(page);
  const [chapter, movingAttr] = await Promise.all([
    stage.getAttribute("data-chapter"),
    stage.getAttribute("data-moving"),
  ]);
  return {
    chapter: chapter ?? "",
    moving: movingAttr === "true",
  };
}

/** Wait until the stage root is mounted and data-moving="false", then flush one paint frame. */
export async function waitForStageSettled(
  page: Page,
  timeoutMs = 20_000
): Promise<StageState> {
  const stage = stageLocator(page);
  await stage.waitFor({ state: "visible", timeout: timeoutMs });
  await page.waitForFunction(
    (testId) => {
      const el = document.querySelector(`[data-testid="${testId}"]`);
      return el !== null && el.getAttribute("data-moving") === "false";
    },
    STAGE_TEST_IDS.stage,
    { timeout: timeoutMs }
  );
  await page.evaluate(
    () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))
  );
  return readStageState(page);
}

/** Wait briefly until data-moving="true" after a transition trigger. */
export async function waitForStageMoving(
  page: Page,
  timeoutMs = 3_000
): Promise<boolean> {
  try {
    await page.waitForFunction(
      (testId) => {
        const el = document.querySelector(`[data-testid="${testId}"]`);
        return el !== null && el.getAttribute("data-moving") === "true";
      },
      STAGE_TEST_IDS.stage,
      { timeout: timeoutMs }
    );
    return true;
  } catch {
    return false;
  }
}

export async function isButtonActionable(locator: Locator): Promise<boolean> {
  try {
    const visible = await locator.isVisible();
    if (!visible) return false;
    return await locator.isEnabled();
  } catch {
    return false;
  }
}

export interface SettledStepRecord {
  index: number;
  chapter: string;
  screenshotPath: string | null;
}

/**
 * Step through the entire journey using landing-next, waiting until
 * data-moving="false" at every step and saving a settled screenshot when
 * screenshotDir is provided.
 */
export async function stepThroughJourney(
  page: Page,
  screenshotDir?: string,
  maxSteps = 24
): Promise<SettledStepRecord[]> {
  if (screenshotDir) {
    ensureDir(screenshotDir);
  }

  const steps: SettledStepRecord[] = [];
  let state = await waitForStageSettled(page);

  const recordStep = async (index: number, chapter: string): Promise<void> => {
    let screenshotPath: string | null = null;
    if (screenshotDir) {
      const filename = `step-${String(index).padStart(2, "0")}-${sanitizeSlug(chapter)}.png`;
      screenshotPath = path.join(screenshotDir, filename);
      await page.screenshot({ path: screenshotPath });
    }
    steps.push({ index, chapter, screenshotPath });
  };

  await recordStep(0, state.chapter);

  const nextBtn = page.getByTestId(STAGE_TEST_IDS.next);
  for (let stepIdx = 1; stepIdx <= maxSteps; stepIdx++) {
    if (state.chapter === "end" || !(await isButtonActionable(nextBtn))) {
      break;
    }

    const beforeChapter = state.chapter;
    await nextBtn.click();
    await waitForStageMoving(page, 1_500);
    state = await waitForStageSettled(page);

    if (state.chapter === beforeChapter) {
      break;
    }
    await recordStep(stepIdx, state.chapter);
  }

  return steps;
}

export interface ReversalResult {
  direction: "forward-then-prev" | "prev-then-next";
  startChapter: string;
  wasMovingOnReverse: boolean;
  settledChapter: string;
}

/**
 * Trigger a transition and reverse it mid-glide while data-moving="true".
 * Returns startChapter, whether the stage was actively moving when reversed,
 * and settledChapter once data-moving returns to "false".
 */
export async function reverseMidTransition(
  page: Page,
  direction: "forward-then-prev" | "prev-then-next" = "forward-then-prev",
  midDelayMs = 400
): Promise<ReversalResult> {
  const startState = await waitForStageSettled(page);
  const triggerBtn =
    direction === "forward-then-prev"
      ? page.getByTestId(STAGE_TEST_IDS.next)
      : page.getByTestId(STAGE_TEST_IDS.prev);
  const reverseBtn =
    direction === "forward-then-prev"
      ? page.getByTestId(STAGE_TEST_IDS.prev)
      : page.getByTestId(STAGE_TEST_IDS.next);

  await triggerBtn.click();
  const enteredMoving = await waitForStageMoving(page, 2_500);
  if (enteredMoving && midDelayMs > 0) {
    await page.waitForTimeout(midDelayMs);
  }

  const midState = await readStageState(page);
  await reverseBtn.click();

  const settledState = await waitForStageSettled(page);
  return {
    direction,
    startChapter: startState.chapter,
    wasMovingOnReverse: midState.moving || enteredMoving,
    settledChapter: settledState.chapter,
  };
}

/**
 * Step forward with landing-next until map hotspots (hotspot-<id>) are visible.
 */
export async function navigateToHotspots(page: Page, maxSteps = 24): Promise<number> {
  await waitForStageSettled(page);
  const hotspots = page.locator(`[data-testid^="${STAGE_TEST_IDS.hotspotPrefix}"]`);

  const nextBtn = page.getByTestId(STAGE_TEST_IDS.next);
  for (let i = 0; i < maxSteps; i++) {
    if ((await hotspots.count()) > 0 && (await hotspots.first().isVisible())) {
      return hotspots.count();
    }
    if (!(await isButtonActionable(nextBtn))) {
      break;
    }
    const prev = await readStageState(page);
    await nextBtn.click();
    await waitForStageMoving(page, 1_500);
    const next = await waitForStageSettled(page);
    if (next.chapter === prev.chapter || next.chapter === "end") {
      break;
    }
  }

  return hotspots.count();
}

export interface HotspotCheckResult {
  mapChapter: string;
  hotspotTestId: string;
  hotspotId: string;
  kind: "stop" | "map-link";
  settledChapter: string;
  ticketTestId: string | null;
  ticketVisible: boolean;
}

interface HotspotDescriptor {
  testId: string;
  id: string;
  poiId: string;
  isMapSwitch: boolean;
}

async function readVisibleHotspots(page: Page): Promise<HotspotDescriptor[]> {
  const hotspots = page.locator(`[data-testid^="${STAGE_TEST_IDS.hotspotPrefix}"]`);
  const count = await hotspots.count();
  const list: HotspotDescriptor[] = [];

  for (let i = 0; i < count; i++) {
    const item = hotspots.nth(i);
    if (!(await item.isVisible())) continue;
    const testId = (await item.getAttribute("data-testid")) ?? "";
    if (!testId.startsWith(STAGE_TEST_IDS.hotspotPrefix)) continue;
    const id = testId.slice(STAGE_TEST_IDS.hotspotPrefix.length);
    const explicitPoi =
      (await item.getAttribute("data-poi-id")) ??
      (await item.getAttribute("data-stop-id"));
    list.push({
      testId,
      id,
      poiId: explicitPoi || id,
      isMapSwitch: id.includes("map"),
    });
  }

  // Visit stop hotspots on the current map before map-switching links (e.g. go-to-kawaguchiko-map).
  return list.sort((a, b) => Number(a.isMapSwitch) - Number(b.isMapSwitch));
}

/**
 * Click every map hotspot across reachable maps (e.g. map:tokyo and map:kawaguchiko).
 * For each stop hotspot, asserts ticket-<poi_id> appears and returns via back-to-map.
 * For each map-switch hotspot, enters the linked map and checks all of its hotspots too.
 */
export async function openAllHotspotsAndVerifyTickets(
  page: Page
): Promise<HotspotCheckResult[]> {
  const results: HotspotCheckResult[] = [];
  const visitedMaps = new Set<string>();
  const backToMapBtn = page.getByTestId(STAGE_TEST_IDS.backToMap);

  const inspectCurrentMap = async (): Promise<void> => {
    const mapState = await waitForStageSettled(page);
    if (visitedMaps.has(mapState.chapter)) return;
    visitedMaps.add(mapState.chapter);

    const descriptors = await readVisibleHotspots(page);
    for (const desc of descriptors) {
      const hotspot = page.getByTestId(desc.testId);
      await hotspot.waitFor({ state: "visible", timeout: 10_000 });
      await hotspot.click();
      await waitForStageMoving(page, 1_500);
      const settled = await waitForStageSettled(page);

      if (settled.chapter.startsWith("map:")) {
        results.push({
          mapChapter: mapState.chapter,
          hotspotTestId: desc.testId,
          hotspotId: desc.id,
          kind: "map-link",
          settledChapter: settled.chapter,
          ticketTestId: null,
          ticketVisible: true,
        });
        await inspectCurrentMap();
        continue;
      }

      const derivedPoi = settled.chapter.startsWith("stop:")
        ? settled.chapter.slice("stop:".length)
        : desc.poiId;
      const ticketTestId = `${STAGE_TEST_IDS.ticketPrefix}${derivedPoi}`;
      const ticket = page.getByTestId(ticketTestId);
      let ticketVisible = false;
      try {
        await ticket.waitFor({ state: "visible", timeout: 8_000 });
        ticketVisible = true;
      } catch {
        ticketVisible = false;
      }

      results.push({
        mapChapter: mapState.chapter,
        hotspotTestId: desc.testId,
        hotspotId: desc.id,
        kind: "stop",
        settledChapter: settled.chapter,
        ticketTestId,
        ticketVisible,
      });

      if (await isButtonActionable(backToMapBtn)) {
        await backToMapBtn.click();
        await waitForStageMoving(page, 1_500);
        await waitForStageSettled(page);
      }
    }
  };

  await inspectCurrentMap();
  return results;
}
