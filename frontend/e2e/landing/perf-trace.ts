import fs from "node:fs";
import path from "node:path";
import type { CDPSession, Page } from "@playwright/test";
import { STAGE_TEST_IDS, ensureDir } from "./stage-contract";

export const TARGET_FPS = 55;
export const TARGET_FRAME_BUDGET_MS = 1000 / TARGET_FPS; // 18.18ms

export interface RawFrameSample {
  timestamp: number;
  deltaMs: number;
  moving: boolean;
  chapter: string;
}

export interface PerfTraceReport {
  viewport: string;
  targetFps: number;
  frameBudgetMs: number;
  totalFrames: number;
  transitionFrames: number;
  overallDurationMs: number;
  overallFps: number;
  transitionDurationMs: number;
  transitionFps: number;
  droppedFrames: number;
  severeDroppedFrames: number;
  droppedFramePct: number;
  p50FrameMs: number;
  p95FrameMs: number;
  maxFrameMs: number;
  verdict: "PASS" | "FAIL";
  tracePath: string | null;
}

interface FrameProbeWindow extends Window {
  __landingFrameProbe?: {
    running: boolean;
    rafId: number | null;
    lastTs: number | null;
    samples: RawFrameSample[];
  };
}

function percentile(sorted: readonly number[], p: number): number {
  if (sorted.length === 0) return 0;
  const idx = Math.min(
    sorted.length - 1,
    Math.max(0, Math.ceil((p / 100) * sorted.length) - 1)
  );
  return sorted[idx] ?? 0;
}

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

export interface ActivePerfSession {
  stop: (outputDir: string) => Promise<PerfTraceReport>;
}

/**
 * Starts both an in-page rAF frame-delta collector (tagged with stage
 * data-moving / data-chapter) and a Chromium CDP performance trace.
 */
export async function startLandingPerfTrace(
  page: Page,
  viewport: string
): Promise<ActivePerfSession> {
  let cdp: CDPSession | null = null;
  const traceChunks: string[] = [];

  try {
    cdp = await page.context().newCDPSession(page);
    cdp.on("Tracing.dataCollected", (event: { value?: unknown[] }) => {
      if (Array.isArray(event.value)) {
        traceChunks.push(JSON.stringify(event.value));
      }
    });
    await cdp.send("Tracing.start", {
      categories: [
        "devtools.timeline",
        "disabled-by-default-devtools.timeline.frame",
        "blink.user_timing",
        "gpu",
      ].join(","),
      transferMode: "ReportEvents",
    });
  } catch {
    cdp = null;
  }

  await page.evaluate((stageTestId) => {
    const win = window as FrameProbeWindow;
    if (win.__landingFrameProbe?.rafId != null) {
      cancelAnimationFrame(win.__landingFrameProbe.rafId);
    }
    const probe = {
      running: true,
      rafId: null as number | null,
      lastTs: null as number | null,
      samples: [] as RawFrameSample[],
    };
    win.__landingFrameProbe = probe;

    const tick = (ts: number) => {
      if (!probe.running) return;
      if (probe.lastTs !== null) {
        const el = document.querySelector(`[data-testid="${stageTestId}"]`);
        const moving = el?.getAttribute("data-moving") === "true";
        const chapter = el?.getAttribute("data-chapter") ?? "";
        probe.samples.push({
          timestamp: ts,
          deltaMs: ts - probe.lastTs,
          moving,
          chapter,
        });
      }
      probe.lastTs = ts;
      probe.rafId = requestAnimationFrame(tick);
    };

    probe.rafId = requestAnimationFrame(tick);
  }, STAGE_TEST_IDS.stage);

  return {
    stop: async (outputDir: string): Promise<PerfTraceReport> => {
      ensureDir(outputDir);

      const samples = await page.evaluate(() => {
        const win = window as FrameProbeWindow;
        const probe = win.__landingFrameProbe;
        if (!probe) return [] as RawFrameSample[];
        probe.running = false;
        if (probe.rafId !== null) {
          cancelAnimationFrame(probe.rafId);
          probe.rafId = null;
        }
        return probe.samples;
      });

      let tracePath: string | null = null;
      if (cdp) {
        try {
          const completePromise = new Promise<void>((resolve) => {
            cdp?.once("Tracing.tracingComplete", () => resolve());
            setTimeout(() => resolve(), 5_000);
          });
          await cdp.send("Tracing.end");
          await completePromise;
          tracePath = path.join(outputDir, "perf-trace.json");
          const flattened = traceChunks
            .map((chunk) => chunk.slice(1, -1))
            .filter((part) => part.length > 0)
            .join(",");
          fs.writeFileSync(tracePath, `{"traceEvents":[${flattened}]}\n`, "utf-8");
        } catch {
          tracePath = null;
        } finally {
          await cdp.detach().catch(() => undefined);
        }
      }

      const movingSamples = samples.filter((s) => s.moving);
      const evalSamples = movingSamples.length > 0 ? movingSamples : samples;

      const overallDurationMs = samples.reduce((acc, s) => acc + s.deltaMs, 0);
      const transitionDurationMs = evalSamples.reduce((acc, s) => acc + s.deltaMs, 0);

      const overallFps =
        overallDurationMs > 0 ? (samples.length * 1000) / overallDurationMs : 0;
      const transitionFps =
        transitionDurationMs > 0
          ? (evalSamples.length * 1000) / transitionDurationMs
          : 0;

      // Dropped frames against the 55 fps budget (delta > 18.18ms)
      const droppedFrames = evalSamples.filter(
        (s) => s.deltaMs > TARGET_FRAME_BUDGET_MS
      ).length;
      const severeDroppedFrames = evalSamples.filter((s) => s.deltaMs > 33.33).length;
      const droppedFramePct =
        evalSamples.length > 0 ? (droppedFrames / evalSamples.length) * 100 : 0;

      const sortedDeltas = evalSamples.map((s) => s.deltaMs).sort((a, b) => a - b);
      const p50FrameMs = percentile(sortedDeltas, 50);
      const p95FrameMs = percentile(sortedDeltas, 95);
      const maxFrameMs = sortedDeltas[sortedDeltas.length - 1] ?? 0;

      const verdict: "PASS" | "FAIL" =
        evalSamples.length > 0 && transitionFps >= TARGET_FPS ? "PASS" : "FAIL";

      const report: PerfTraceReport = {
        viewport,
        targetFps: TARGET_FPS,
        frameBudgetMs: round2(TARGET_FRAME_BUDGET_MS),
        totalFrames: samples.length,
        transitionFrames: movingSamples.length,
        overallDurationMs: round2(overallDurationMs),
        overallFps: round2(overallFps),
        transitionDurationMs: round2(transitionDurationMs),
        transitionFps: round2(transitionFps),
        droppedFrames,
        severeDroppedFrames,
        droppedFramePct: round2(droppedFramePct),
        p50FrameMs: round2(p50FrameMs),
        p95FrameMs: round2(p95FrameMs),
        maxFrameMs: round2(maxFrameMs),
        verdict,
        tracePath,
      };

      fs.writeFileSync(
        path.join(outputDir, "perf-report.json"),
        `${JSON.stringify(report, null, 2)}\n`,
        "utf-8"
      );

      return report;
    },
  };
}
