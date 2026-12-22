import * as THREE from "three";
import type { SparkRenderer } from "@sparkjsdev/spark";

/**
 * Water shimmer and drifting mist, added inside Spark's own vertex shader.
 *
 * Splats are never re-sorted or regenerated for this, so it costs almost nothing per frame.
 * Written against @sparkjsdev/spark 2.4.0: keep that version pinned. If the shader changes,
 * addLife() throws and the stop falls back to its still.
 */
export type LifeUniforms = {
  uMask: { value: THREE.Texture };
  uToWorld: { value: THREE.Matrix4 };
  /** Focal length / image width, focal length / image height. */
  uLens: { value: THREE.Vector2 };
  /** Water amount, mist amount, water seconds, mist seconds. */
  uLife: { value: THREE.Vector4 };
};

export function createLifeUniforms(): LifeUniforms {
  const blank = new THREE.DataTexture(new Uint8Array(4), 1, 1);
  blank.needsUpdate = true;
  return {
    uMask: { value: blank },
    uToWorld: { value: new THREE.Matrix4() },
    uLens: { value: new THREE.Vector2(1, 1) },
    uLife: { value: new THREE.Vector4() },
  };
}

const HEAD = /* glsl */ `
precision highp sampler2D;
uniform sampler2D uMask;
uniform mat4 uToWorld;
uniform vec2 uLens;
uniform vec4 uLife;
float lHash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float lNoise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(lHash(i), lHash(i + vec2(1, 0)), f.x), mix(lHash(i + vec2(0, 1)), lHash(i + vec2(1, 1)), f.x), f.y);
}
`;

const BODY = /* glsl */ `
    if (uLife.x + uLife.y > 0.0) {
      vec3 wp = (uToWorld * vec4(viewCenter, 1.0)).xyz;
      float wz = max(-wp.z, 0.01), lz = log(wz), T = uLife.z;
      vec2 uv = vec2(0.5 + wp.x / wz * uLens.x, 0.5 - wp.y / wz * uLens.y);  // where this splat sits in the still
      vec3 mk = textureLod(uMask, uv, 0.0).rgb;
      float water = mk.r * (1.0 - smoothstep(0.07, 0.14, abs(lz - (mk.b * 4.0 + 2.5))));

      // leave twigs, reeds and stone alone: away from the sunlit left side, only blue splats are water
      water *= max(smoothstep(0.27, 0.19, uv.x), smoothstep(0.0, 0.07, rgba.b - rgba.r * 0.97));

      if (water > 0.01 && uLife.x > 0.0) {
        float w = water * uLife.x, near = smoothstep(95.0, 35.0, wz);
        vec2 p = vec2(wp.x * 5.2, lz * 92.0);
        float a = lNoise(p + vec2(T * 0.55, T * 0.80));
        float b = lNoise(p * vec2(1.37, 1.21) + vec2(-T * 0.70, T * 0.45) + 17.0);
        float breeze = lNoise(vec2(wp.x * 0.16 + T * 0.07, lz * 9.0 - T * 0.10));      // calm and ruffled patches
        float ripple = (a + b - 1.0) * mix(0.5, 1.2, breeze);
        rgba.rgb *= 1.0 + w * (0.17 * ripple * mix(0.45, 1.0, near) + 0.05 * (breeze - 0.5));
        float lum = dot(rgba.rgb, vec3(0.3, 0.59, 0.11));
        float gold = smoothstep(0.0, 0.25, rgba.r - rgba.b) * smoothstep(0.38, 0.75, lum);
        float glint = smoothstep(0.36, 0.62, a * b);
        rgba.rgb += w * glint * (vec3(0.30, 0.21, 0.10) * gold + vec3(0.035, 0.045, 0.055));
        rgba.rgb *= 1.0 - w * gold * 0.10 * (1.0 - glint);
        viewCenter.x += (a - 0.5) * wz * 0.0009 * w;      // reflections sway by about a pixel
        clipCenter = projectionMatrix * vec4(viewCenter, 1.0);
      }

      float veil = mk.g * max(smoothstep(140.0, 165.0, wz), water);
      if (veil > 0.004 && uLife.y > 0.0) {
        float M = uLife.w;
        vec2 q = vec2(uv.x * 6.0, uv.y * 20.0);
        float m = lNoise(q + vec2(-M * 0.16, M * 0.03)) * 0.58
                + lNoise(q * vec2(2.3, 1.9) + vec2(-M * 0.30, -M * 0.05) + 9.0) * 0.30
                + lNoise(q * vec2(5.1, 3.4) + vec2(-M * 0.52, M * 0.08) + 31.0) * 0.12;
        m = smoothstep(0.30, 0.68, m);       // clear gaps between the banks, so the drift is easy to see
        vec3 tint = mix(vec3(1.0, 0.86, 0.72), vec3(0.83, 0.87, 0.95), smoothstep(0.04, 0.42, uv.x));
        rgba.rgb = mix(rgba.rgb, tint, clamp(veil * (0.16 + 0.80 * m) * uLife.y, 0.0, 0.92));
      }
    }
`;

const HOOK = "    vRgba = rgba;";
const MAIN = "void main() {";

export function addLife(spark: SparkRenderer): void {
  const material = spark.material;
  const source = material.vertexShader;
  if (source.split(HOOK).length !== 2 || !source.includes(MAIN)) {
    throw new Error("splat-life: Spark's vertex shader has changed; this was written for 2.4.0");
  }
  material.vertexShader = source.replace(HOOK, () => BODY + HOOK).replace(MAIN, () => HEAD + MAIN);
  material.needsUpdate = true;
}
