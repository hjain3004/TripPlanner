/**
 * Reversible C1-continuous camera glide controller & wheel/trackpad coalescer
 * for the Phase 1 Japan globe scene.
 *
 * Lives in src/lib/motion/ so motion math and timing constants stay isolated
 * from UI presentation code.
 */

export type GlobeTarget = 0 | 1;

export interface GlideTimingParams {
  durationSec: number;
  decelPower: number;
  accelSoftness: number;
}

export interface GlideSnapshot {
  progress: number;
  velocity: number;
  target: GlobeTarget;
  isMoving: boolean;
  settledAt: GlobeTarget | null;
  phaseLabel: "invitation" | "finding-japan" | "across-scale" | "fuji-arrival";
  activeSpace: "globe" | "lakeshore";
}

/**
 * Computes a C1-continuous trajectory q(u) = p1 + a * u^k + b * u^(k+1)
 * where u = 1 - tau (tau in [0, 1]).
 *
 * Properties:
 * - q(1) = p0 (exact position match at tau = 0)
 * - dp/dt|_{tau=0} = v0 (exact velocity match on mid-glide reversal!)
 * - q(0) = p1 (exact arrival at target)
 * - dp/dt|_{tau=1} = 0 (zero velocity at rest)
 * - d2p/dt2|_{tau=1} = 0 for k > 2 (long, soothing deceleration to zero)
 */
export class ReversibleGlideController {
  private p = 0;
  private v = 0;
  private target: GlobeTarget = 0;
  private moving = false;

  // Active segment parameters
  private p0 = 0;
  private p1 = 0;
  private a = 0;
  private b = 0;
  private k = 3.2;
  private segDuration = 3.55;
  private segElapsed = 0;
  private fromRest = true;
  private accelSoftness = 0.35;

  private timing: GlideTimingParams;

  constructor(timing: GlideTimingParams) {
    this.timing = { ...timing };
  }

  public setTiming(timing: GlideTimingParams): void {
    this.timing = { ...timing };
    if (this.moving) {
      // Smoothly re-solve from current position and velocity with new curve parameters
      this.retarget(this.target, true);
    }
  }

  public snapToProgress(progress: number): void {
    const clamped = Math.max(0, Math.min(1, progress));
    this.p = clamped;
    this.v = 0;
    this.target = clamped >= 0.5 ? 1 : 0;
    this.moving = false;
    this.segElapsed = 0;
  }

  public snapTo(target: GlobeTarget): void {
    this.target = target;
    this.p = target;
    this.v = 0;
    this.moving = false;
    this.segElapsed = 0;
  }

  public setTarget(nextTarget: GlobeTarget): boolean {
    if (nextTarget === this.target && (this.moving || Math.abs(this.p - nextTarget) < 1e-4)) {
      return false;
    }
    this.retarget(nextTarget, false);
    return true;
  }

  private retarget(nextTarget: GlobeTarget, preserveOnly: boolean): void {
    this.target = nextTarget;
    const dist = nextTarget - this.p;
    if (Math.abs(dist) < 1e-4 && Math.abs(this.v) < 1e-4) {
      this.snapTo(nextTarget);
      return;
    }

    const absDist = Math.abs(dist);
    const baseDur = Math.max(0.6, this.timing.durationSec);
    // Scale duration naturally for partial distances (reversals feel balanced, never sluggish or snappy)
    const distanceFactor = Math.max(0.45, 0.32 + 0.68 * absDist);
    // Add modest braking time if reversing against meaningful velocity
    const opposingVelocity = dist * this.v < 0 ? Math.abs(this.v) : 0;
    const brakeBoost = opposingVelocity * 0.45;
    const dur = Math.max(0.65, baseDur * distanceFactor + brakeBoost);

    const k = Math.max(2.0, Math.min(5.0, this.timing.decelPower));
    const wasResting = !preserveOnly && Math.abs(this.v) < 1e-3;

    // Preserve exact velocity m0 = v * dur, but guard extreme boundary overshoot
    let m0 = this.v * dur;
    if (opposingVelocity > 0.001) {
      // Max braking room before hitting 0 or 1 boundary
      const margin = this.v > 0 ? Math.max(0.005, 1 - this.p) : Math.max(0.005, this.p);
      // Approximate peak overshoot for q(u) is ~|m0| / (k * 2.5)
      const maxSafeM0 = margin * k * 2.2;
      if (Math.abs(m0) > maxSafeM0) {
        // Reduce segment duration proportionally to tighten braking arc while preserving v0
        const scale = Math.max(0.35, maxSafeM0 / Math.abs(m0));
        this.segDuration = Math.max(0.55, dur * scale);
        m0 = this.v * this.segDuration;
      } else {
        this.segDuration = dur;
      }
    } else {
      this.segDuration = dur;
    }

    this.p0 = this.p;
    this.p1 = nextTarget;
    this.k = k;
    this.b = k * dist - m0;
    this.a = m0 - (k + 1) * dist;
    this.segElapsed = 0;
    this.fromRest = wasResting;
    this.accelSoftness = Math.max(0.1, Math.min(0.85, this.timing.accelSoftness));
    this.moving = true;
  }

  /**
   * Advances simulation by dt seconds (clamped to prevent tab-switch jumps).
   * Returns true if a frame should be rendered.
   */
  public step(dtSec: number): boolean {
    if (!this.moving) return false;

    const dt = Math.min(Math.max(dtSec, 0), 0.05);
    this.segElapsed += dt;

    if (this.segElapsed >= this.segDuration) {
      this.p = this.p1;
      this.v = 0;
      this.moving = false;
      return true;
    }

    const rawTau = this.segElapsed / this.segDuration;

    if (this.fromRest) {
      // Gentle start-ramp shaping while preserving C1 zero-velocity endpoints
      const gamma = 0.85 + this.accelSoftness * 0.55; // ~1.04 at default 0.35
      const tau = Math.pow(rawTau, gamma);
      const dTauDt = (gamma * Math.pow(Math.max(rawTau, 1e-5), gamma - 1)) / this.segDuration;
      const u = 1 - tau;
      const ukMinus1 = Math.pow(u, this.k - 1);
      const uk = ukMinus1 * u;
      this.p = this.p1 + this.a * uk + this.b * uk * u;
      const dpDtau = -(this.k * this.a * ukMinus1 + (this.k + 1) * this.b * uk);
      this.v = dpDtau * dTauDt;
    } else {
      const u = 1 - rawTau;
      const ukMinus1 = Math.pow(u, this.k - 1);
      const uk = ukMinus1 * u;
      this.p = this.p1 + this.a * uk + this.b * uk * u;
      const dpDtau = -(this.k * this.a * ukMinus1 + (this.k + 1) * this.b * uk);
      this.v = dpDtau / this.segDuration;
    }

    // Hard safety clamp in [0, 1]
    if (this.p < 0) {
      this.p = 0;
      if (this.v < 0) this.v = 0;
    } else if (this.p > 1) {
      this.p = 1;
      if (this.v > 0) this.v = 0;
    }

    // Settle cleanly once visually indistinguishable from rest (<0.15% remaining in final quarter)
    if (rawTau > 0.72 && Math.abs(this.p1 - this.p) < 0.0015 && Math.abs(this.v) < 0.02) {
      this.p = this.p1;
      this.v = 0;
      this.moving = false;
    }

    return true;
  }

  public getSnapshot(): GlideSnapshot {
    const settledAt: GlobeTarget | null = this.moving
      ? null
      : this.p < 0.5
        ? 0
        : 1;
    const phaseLabel =
      this.p < 0.05
        ? "invitation"
        : this.p < 0.28
          ? "finding-japan"
          : this.p < 0.76
            ? "across-scale"
            : "fuji-arrival";

    return {
      progress: this.p,
      velocity: this.v,
      target: this.target,
      isMoving: this.moving,
      settledAt,
      phaseLabel,
      activeSpace: this.p < 0.6 ? "globe" : "lakeshore",
    };
  }
}

/**
 * Coalesces trackpad momentum bursts so one flick causes exactly one move,
 * while accepting genuine direction reversals immediately and yielding cleanly
 * to native page scroll at chapter boundaries.
 */
export class WheelIntentCoalescer {
  private lastEventTime = 0;
  private lastAbsDelta = 0;
  private latchedDir: -1 | 0 | 1 = 0;
  private lastTriggerTime = 0;

  public classify(
    deltaY: number,
    nowMs: number,
    snapshot: GlideSnapshot
  ): "forward" | "reverse" | "absorb" | "passthrough" {
    const absDelta = Math.abs(deltaY);
    if (absDelta < 2) {
      return snapshot.isMoving ? "absorb" : "passthrough";
    }

    const dir: -1 | 1 = deltaY > 0 ? 1 : -1;
    const gapMs = nowMs - this.lastEventTime;
    const isFreshGesture = gapMs > 180;
    const isNewSpike = !isFreshGesture && absDelta > this.lastAbsDelta * 1.8 && absDelta >= 24 && nowMs - this.lastTriggerTime > 380;

    this.lastEventTime = nowMs;
    this.lastAbsDelta = absDelta;

    // 1. Mid-glide handling: accept genuine reversal immediately; absorb same-direction inertia
    if (snapshot.isMoving) {
      const currentDir: -1 | 1 = snapshot.target === 1 ? 1 : -1;
      if (dir !== currentDir && absDelta >= 6) {
        this.latchedDir = dir;
        this.lastTriggerTime = nowMs;
        return dir === 1 ? "forward" : "reverse";
      }
      return "absorb";
    }

    // 2. Settled at Invitation (p === 0)
    if (snapshot.settledAt === 0) {
      if (dir === -1) {
        // Already at top boundary: let native scroll / rubber-band proceed
        this.latchedDir = 0;
        return "passthrough";
      }
      // Forward scroll down
      if (this.latchedDir === 1 && !isFreshGesture && !isNewSpike) {
        return "absorb";
      }
      this.latchedDir = 1;
      this.lastTriggerTime = nowMs;
      return "forward";
    }

    // 3. Settled at Japan Coastal Approach (p === 1)
    if (snapshot.settledAt === 1) {
      if (dir === -1) {
        // Reverse back toward opening globe
        if (this.latchedDir === -1 && !isFreshGesture && !isNewSpike) {
          return "absorb";
        }
        this.latchedDir = -1;
        this.lastTriggerTime = nowMs;
        return "reverse";
      }
      // dir === +1 (scroll down past chapter boundary)
      // Absorb lingering inertia tail of the SAME downward flick that just arrived
      if (this.latchedDir === 1 && !isFreshGesture) {
        return "absorb";
      }
      // Fresh downward scroll gesture -> yield cleanly to native page scroll!
      this.latchedDir = 0;
      return "passthrough";
    }

    return "passthrough";
  }

  public reset(): void {
    this.latchedDir = 0;
    this.lastAbsDelta = 0;
  }
}

export function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}
