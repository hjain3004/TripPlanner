"use client";

import { useEffect, useRef } from "react";
import { JapanGlobeScene } from "./globe-scene";
import type { LandingTuningConfig } from "@/themes/landing-japan-presets";
import type { GlideSnapshot, GlobeTarget } from "@/lib/motion/globe-glide-controller";

export interface GlobeCanvasHandle {
  setTarget: (target: GlobeTarget) => void;
  snapTo: (target: GlobeTarget) => void;
  snapToProgress: (p: number) => void;
  getSnapshot: () => GlideSnapshot;
  applyTuning: (partial: Partial<LandingTuningConfig>) => void;
  resetTuning: () => void;
}

interface GlobeCanvasProps {
  tuning: LandingTuningConfig;
  initialTarget: GlobeTarget;
  onReady: (handle: GlobeCanvasHandle) => void;
  onSnapshot: (snap: GlideSnapshot) => void;
  onFallback: (reason: string) => void;
}

export default function GlobeCanvas({
  tuning,
  initialTarget,
  onReady,
  onSnapshot,
  onFallback,
}: GlobeCanvasProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<JapanGlobeScene | null>(null);
  const onReadyRef = useRef(onReady);
  const onSnapshotRef = useRef(onSnapshot);
  const onFallbackRef = useRef(onFallback);

  useEffect(() => {
    onReadyRef.current = onReady;
    onSnapshotRef.current = onSnapshot;
    onFallbackRef.current = onFallback;
  }, [onReady, onSnapshot, onFallback]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let cancelled = false;
    let scene: JapanGlobeScene | null = null;

    try {
      scene = new JapanGlobeScene(host, tuning, () => {
        onFallbackRef.current("webgl-context-lost");
      });
      sceneRef.current = scene;

      const unsubscribe = scene.subscribe((snap) => {
        if (!cancelled) onSnapshotRef.current(snap);
      });

      const handle: GlobeCanvasHandle = {
        setTarget: (t) => scene?.setTarget(t),
        snapTo: (t) => scene?.snapTo(t),
        snapToProgress: (p) => scene?.snapToProgress(p),
        getSnapshot: () =>
          scene?.getSnapshot() ?? {
            progress: 0,
            velocity: 0,
            target: 0,
            isMoving: false,
            settledAt: 0,
            phaseLabel: "invitation",
            activeSpace: "globe",
          },
        applyTuning: (partial) => scene?.applyTuning(partial),
        resetTuning: () => scene?.resetTuning(),
      };

      scene
        .loadGeography()
        .then(() => {
          if (cancelled || !scene) return;
          if (initialTarget !== 0) {
            scene.snapTo(initialTarget);
          }
          onReadyRef.current(handle);
        })
        .catch(() => {
          if (!cancelled) onFallbackRef.current("geography-load-failed");
        });

      return () => {
        cancelled = true;
        unsubscribe();
        scene?.dispose();
        sceneRef.current = null;
      };
    } catch {
      onFallbackRef.current("webgl-init-failed");
      return undefined;
    }
    // Mount once; subsequent tuning changes flow imperatively via applyTuning below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    sceneRef.current?.applyTuning(tuning);
  }, [tuning]);

  return (
    <div
      ref={hostRef}
      className="h-full w-full"
      role="img"
      aria-label="Sunlit globe showing Japan and the surrounding Pacific"
    />
  );
}
