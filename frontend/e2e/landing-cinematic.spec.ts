import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { startLandingPerfTrace, TARGET_FPS } from "./landing/perf-trace";
import {
  BASE_URL,
  CINEMATIC_VIEWPORTS,
  REPORTS_ROOT,
  STAGE_TEST_IDS,
  ensureDir,
  isButtonActionable,
  navigateToHotspots,
  openAllHotspotsAndVerifyTickets,
  readStageState,
  reverseMidTransition,
  stageLocator,
  stepThroughJourney,
  viewportReportDir,
  waitForStageMoving,
  waitForStageSettled,
} from "./landing/stage-contract";

for (const vp of CINEMATIC_VIEWPORTS) {
  test.describe(`Cinematic Japan landing journey (${vp.name})`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } });

    test(`steps through whole journey and screenshots every settled step (${vp.name})`, async ({
      page,
    }) => {
      test.setTimeout(120_000);
      const outDir = viewportReportDir(vp.name);
      await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
      await expect(stageLocator(page)).toBeVisible({ timeout: 15_000 });

      const steps = await stepThroughJourney(page, outDir);
      expect(steps.length).toBeGreaterThanOrEqual(2);

      for (const step of steps) {
        expect(step.chapter.length).toBeGreaterThan(0);
        expect(step.screenshotPath).not.toBeNull();
        expect(fs.existsSync(step.screenshotPath!)).toBe(true);
        expect(fs.statSync(step.screenshotPath!).size).toBeGreaterThan(0);
      }

      console.log(
        `[${vp.name}] Settled steps (${steps.length}): ${steps.map((s) => s.chapter).join(" -> ")}`
      );
    });

    test(`reverses mid-transition across at least three transitions (${vp.name})`, async ({
      page,
    }) => {
      test.setTimeout(120_000);
      await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
      await waitForStageSettled(page);

      const reversals = [];
      const nextBtn = page.getByTestId(STAGE_TEST_IDS.next);
      const prevBtn = page.getByTestId(STAGE_TEST_IDS.prev);

      // Walk forward and test mid-transition reversals on at least 3 distinct transitions
      // where both forward and reverse controls are enabled.
      for (let attempt = 0; attempt < 16 && reversals.length < 3; attempt++) {
        const canNext = await isButtonActionable(nextBtn);
        const canPrev = await isButtonActionable(prevBtn);

        if (canNext && canPrev) {
          const result = await reverseMidTransition(page, "forward-then-prev");
          expect(result.wasMovingOnReverse).toBe(true);
          expect(result.settledChapter).toBe(result.startChapter);
          reversals.push(result);

          // Advance one settled step forward so the next reversal tests a distinct transition.
          if (reversals.length < 3 && (await isButtonActionable(nextBtn))) {
            await nextBtn.click();
            await waitForStageMoving(page, 1_500);
            await waitForStageSettled(page);
          }
        } else if (canNext) {
          // Opening chapter has landing-prev disabled; step forward once to reach reversible chapters.
          const before = await readStageState(page);
          await nextBtn.click();
          await waitForStageMoving(page, 1_500);
          const after = await waitForStageSettled(page);
          if (after.chapter === before.chapter) break;
        } else {
          break;
        }
      }

      expect(reversals.length).toBeGreaterThanOrEqual(3);
      console.log(
        `[${vp.name}] Mid-transition reversals verified (${reversals.length}): ${reversals
          .map((r) => `${r.startChapter} (${r.direction})`)
          .join(", ")}`
      );
    });

    test(`opens every map hotspot and verifies its ticket (${vp.name})`, async ({
      page,
    }) => {
      test.setTimeout(120_000);
      await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
      const initialHotspots = await navigateToHotspots(page);
      expect(initialHotspots).toBeGreaterThan(0);

      const results = await openAllHotspotsAndVerifyTickets(page);
      const stopChecks = results.filter((r) => r.kind === "stop");
      expect(stopChecks.length).toBeGreaterThan(0);

      for (const item of stopChecks) {
        expect(
          item.ticketVisible,
          `Expected ${item.ticketTestId} to appear after clicking ${item.hotspotTestId} on ${item.mapChapter}`
        ).toBe(true);
      }

      console.log(
        `[${vp.name}] Verified ${results.length} hotspots (${stopChecks.length} tickets): ${results
          .map((r) =>
            r.kind === "stop"
              ? `${r.hotspotId}=>${r.ticketTestId}`
              : `${r.hotspotId}=>${r.settledChapter}`
          )
          .join(", ")}`
      );
    });

    test(`captures performance trace across step-through and globe transitions against ${TARGET_FPS} fps (${vp.name})`, async ({
      page,
    }) => {
      test.setTimeout(180_000);
      const outDir = viewportReportDir(vp.name);
      await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
      await waitForStageSettled(page);

      const perfSession = await startLandingPerfTrace(page, vp.name);

      // Forward step-through across all chapters (including train -> globe -> arrival)
      await stepThroughJourney(page);

      // Return backward across transitions / globe via landing-prev
      const prevBtn = page.getByTestId(STAGE_TEST_IDS.prev);
      for (let i = 0; i < 16; i++) {
        if (!(await isButtonActionable(prevBtn))) break;
        const before = await readStageState(page);
        await prevBtn.click();
        await waitForStageMoving(page, 1_500);
        const after = await waitForStageSettled(page);
        if (after.chapter === before.chapter) break;
      }

      const report = await perfSession.stop(outDir);
      console.log(
        `[${vp.name}] Perf trace ${report.verdict}: transitionFps=${report.transitionFps} (target >= ${report.targetFps}), ` +
          `droppedFrames=${report.droppedFrames}/${report.transitionFrames || report.totalFrames} (${report.droppedFramePct}%), ` +
          `p95=${report.p95FrameMs}ms, max=${report.maxFrameMs}ms`
      );

      expect(report.totalFrames).toBeGreaterThan(0);
      expect(
        report.verdict,
        `Frame pacing failed ${TARGET_FPS} fps target: transitionFps=${report.transitionFps}, droppedFrames=${report.droppedFrames} (${report.droppedFramePct}%)`
      ).toBe("PASS");
    });
  });
}

test("records full walkthrough video into reports/landing-cinematic/", async ({
  browser,
}) => {
  test.setTimeout(180_000);
  const primaryViewport = CINEMATIC_VIEWPORTS[0]!;
  const videoTempDir = ensureDir(path.join(REPORTS_ROOT, ".video-tmp"));

  const context = await browser.newContext({
    viewport: { width: primaryViewport.width, height: primaryViewport.height },
    recordVideo: {
      dir: videoTempDir,
      size: { width: primaryViewport.width, height: primaryViewport.height },
    },
  });

  const page = await context.newPage();
  const video = page.video();

  await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
  await waitForStageSettled(page);

  // Full forward journey
  await stepThroughJourney(page);

  // Scroll through below-stage landing sections if mounted
  const sections = page.getByTestId("landing-sections");
  if ((await sections.count()) > 0) {
    await sections.scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
  }

  await context.close();

  expect(video).not.toBeNull();
  const recordedPath = await video!.path();
  const finalVideoPath = path.join(
    REPORTS_ROOT,
    `walkthrough-${primaryViewport.name}.webm`
  );
  fs.copyFileSync(recordedPath, finalVideoPath);
  fs.rmSync(videoTempDir, { recursive: true, force: true });

  expect(fs.existsSync(finalVideoPath)).toBe(true);
  expect(fs.statSync(finalVideoPath).size).toBeGreaterThan(0);
  console.log(`Walkthrough video saved to ${finalVideoPath}`);
});
