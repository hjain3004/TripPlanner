"use client";

import { useState } from "react";
import { RotateCcw, SlidersHorizontal, X } from "lucide-react";
import {
  LANDING_PALETTE_PRESETS,
  OPTION_A_PRESET,
  type LandingTuningConfig,
} from "@/themes/landing-japan-presets";
import type { GlideSnapshot, GlobeTarget } from "@/lib/motion/globe-glide-controller";

interface GlobeTuningPanelProps {
  config: LandingTuningConfig;
  snapshot: GlideSnapshot;
  rendererStatus: string;
  onChange: (next: LandingTuningConfig) => void;
  onReset: () => void;
  onSetTarget: (target: GlobeTarget) => void;
  onSnapProgress: (p: number) => void;
  stageTiming: { window: number; dissolve: number; dive: number; settle: number };
  onStageTimingChange: (next: { window: number; dissolve: number; dive: number; settle: number }) => void;
}

const SHOT_LABEL: Record<GlideSnapshot["phaseLabel"], string> = {
  invitation: "01 / 04 · Invitation",
  "finding-japan": "02 / 04 · Find Japan",
  "across-scale": "03 / 04 · Across scale",
  "fuji-arrival": "04 / 04 · Fuji arrival",
};

export default function GlobeTuningPanel({
  config,
  snapshot,
  rendererStatus,
  onChange,
  onReset,
  onSetTarget,
  onSnapProgress,
  stageTiming,
  onStageTimingChange,
}: GlobeTuningPanelProps) {
  const [open, setOpen] = useState(false);

  const update = <K extends keyof LandingTuningConfig>(
    key: K,
    value: LandingTuningConfig[K]
  ) => {
    onChange({ ...config, [key]: value });
  };

  return (
    <div data-native-scroll="true">
      <button
        type="button"
        className="lj-tuning-toggle lj-focusable"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-controls="lj-dev-tuning-drawer"
      >
        <SlidersHorizontal size={15} aria-hidden="true" />
        <span>Tune scene</span>
      </button>

      {open ? (
        <aside
          id="lj-dev-tuning-drawer"
          className="lj-tuning-panel"
          aria-label="Development scene tuning panel"
          data-native-scroll="true"
        >
          <div className="lj-tuning-header">
            <strong className="landing-japan-mono text-sm">DEV · PHASE 2 SCENE</strong>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="lj-preset-btn lj-focusable flex items-center gap-1"
                onClick={onReset}
                title="Reset to Option A preset"
              >
                <RotateCcw size={13} aria-hidden="true" />
                <span>Reset</span>
              </button>
              <button
                type="button"
                className="lj-preset-btn lj-focusable"
                onClick={() => setOpen(false)}
                aria-label="Close tuning panel"
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>

          <div className="lj-tuning-row">
            <span className="lj-tuning-label">
              <span>Shot &amp; space</span>
              <span className="landing-japan-mono">{SHOT_LABEL[snapshot.phaseLabel]}</span>
            </span>
            <span className="lj-tuning-label">
              <span>Renderer</span>
              <span className="landing-japan-mono">
                {rendererStatus} · {snapshot.activeSpace}
              </span>
            </span>
            <span className="lj-tuning-label">
              <span>Trajectory</span>
              <span className="landing-japan-mono">
                p={snapshot.progress.toFixed(2)} · v={snapshot.velocity.toFixed(2)}
              </span>
            </span>
            <div className="lj-preset-strip">
              <button
                type="button"
                className="lj-preset-btn lj-focusable"
                data-active={snapshot.target === 0}
                onClick={() => onSetTarget(0)}
              >
                Globe (0)
              </button>
              <button
                type="button"
                className="lj-preset-btn lj-focusable"
                onClick={() => onSnapProgress(0.54)}
              >
                Coast (0.54)
              </button>
              <button
                type="button"
                className="lj-preset-btn lj-focusable"
                data-active={snapshot.target === 1}
                onClick={() => onSetTarget(1)}
              >
                Fuji (1)
              </button>
            </div>
          </div>

          {(["window", "dissolve", "dive", "settle"] as const).map((key) => (
            <div className="lj-tuning-row" key={key}>
              <label className="lj-tuning-label" htmlFor={`stage-${key}`}>
                <span>Stage {key}</span><span>{stageTiming[key].toFixed(2)} sec</span>
              </label>
              <input id={`stage-${key}`} type="range" min={0.3} max={4} step={0.1}
                value={stageTiming[key]} className="lj-tuning-range"
                onChange={(event) => onStageTimingChange({ ...stageTiming, [key]: Number(event.target.value) })} />
            </div>
          ))}

          <div className="lj-tuning-row">
            <label className="lj-tuning-label" htmlFor="tune-duration">
              <span>Glide duration</span>
              <span className="landing-japan-mono">{config.durationSec.toFixed(2)} sec</span>
            </label>
            <input
              id="tune-duration"
              type="range"
              min={1.8}
              max={7.5}
              step={0.05}
              value={config.durationSec}
              onChange={(e) => update("durationSec", Number(e.target.value))}
              className="lj-tuning-range"
            />
          </div>

          <div className="lj-tuning-row">
            <label className="lj-tuning-label" htmlFor="tune-decel">
              <span>Deceleration tail (k)</span>
              <span className="landing-japan-mono">{config.decelPower.toFixed(2)}</span>
            </label>
            <input
              id="tune-decel"
              type="range"
              min={2.0}
              max={4.6}
              step={0.1}
              value={config.decelPower}
              onChange={(e) => update("decelPower", Number(e.target.value))}
              className="lj-tuning-range"
            />
          </div>

          <div className="lj-tuning-row">
            <label className="lj-tuning-label" htmlFor="tune-accel">
              <span>Acceleration softness</span>
              <span className="landing-japan-mono">{config.accelSoftness.toFixed(2)}</span>
            </label>
            <input
              id="tune-accel"
              type="range"
              min={0.1}
              max={0.8}
              step={0.05}
              value={config.accelSoftness}
              onChange={(e) => update("accelSoftness", Number(e.target.value))}
              className="lj-tuning-range"
            />
          </div>

          <div className="lj-tuning-row">
            <label className="lj-tuning-label" htmlFor="tune-warmth">
              <span>Light warmth</span>
              <span className="landing-japan-mono">{Math.round(config.lightWarmth * 100)}%</span>
            </label>
            <input
              id="tune-warmth"
              type="range"
              min={0}
              max={1}
              step={0.02}
              value={config.lightWarmth}
              onChange={(e) => update("lightWarmth", Number(e.target.value))}
              className="lj-tuning-range"
            />
          </div>

          <div className="lj-tuning-row">
            <span className="lj-tuning-label">
              <span>Palette presets</span>
            </span>
            <div className="lj-preset-strip">
              {LANDING_PALETTE_PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  className="lj-preset-btn lj-focusable"
                  data-active={
                    config.accentColor.toLowerCase() === preset.accentColor.toLowerCase()
                  }
                  onClick={() =>
                    onChange({
                      ...config,
                      accentColor: preset.accentColor,
                      skyColor: preset.skyColor,
                      sandColor: preset.sandColor,
                    })
                  }
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          <div className="lj-tuning-swatches">
            <label className="lj-color-field" htmlFor="tune-accent">
              <span>Accent</span>
              <input
                id="tune-accent"
                type="color"
                value={config.accentColor}
                onChange={(e) => update("accentColor", e.target.value)}
              />
            </label>
            <label className="lj-color-field" htmlFor="tune-sky">
              <span>Sky</span>
              <input
                id="tune-sky"
                type="color"
                value={config.skyColor}
                onChange={(e) => update("skyColor", e.target.value)}
              />
            </label>
            <label className="lj-color-field" htmlFor="tune-sand">
              <span>Sand</span>
              <input
                id="tune-sand"
                type="color"
                value={config.sandColor}
                onChange={(e) => update("sandColor", e.target.value)}
              />
            </label>
            <label className="lj-color-field" htmlFor="tune-page">
              <span>Page</span>
              <input
                id="tune-page"
                type="color"
                value={config.pageColor}
                onChange={(e) => update("pageColor", e.target.value)}
              />
            </label>
          </div>

          <p className="lj-hint-line">
            In-memory only (zero browser storage). Default: Option A ({OPTION_A_PRESET.durationSec}{" "}
            sec, k={OPTION_A_PRESET.decelPower}).
          </p>
        </aside>
      ) : null}
    </div>
  );
}
