import * as THREE from "three";
import {
  LANDING_SCENE_COLORS,
  OPTION_A_PRESET,
  type LandingTuningConfig,
} from "@/themes/landing-japan-presets";
import {
  ReversibleGlideController,
  smoothstep,
  type GlideSnapshot,
  type GlobeTarget,
} from "@/lib/motion/globe-glide-controller";

interface LandDataset {
  attribution: string;
  worldScale: number;
  japanScale: number;
  world: number[][];
  japan: number[][];
}

export interface GlobeDiagnostics {
  webglActive: boolean;
  isLoopActive: boolean;
  activeSpace: "globe" | "lakeshore";
  phaseLabel: GlideSnapshot["phaseLabel"];
  glideCount: number;
  totalFramesRendered: number;
  idleFramesAfterSettle: number;
  movingFrameTimesMs: number[];
  firstGlideFrameTimesMs: number[];
  warmGlideFrameTimesMs: number[];
  seamPeakFrameMs: number | null;
  p95FrameMs: number | null;
  fpsP95: number | null;
  progress: number;
  velocity: number;
  target: GlobeTarget;
  dpr: number;
  shadowsEnabled: boolean;
  drawCalls: number;
}

declare global {
  interface Window {
    __TRIPWISE_GLOBE_METRICS__?: GlobeDiagnostics;
    __TRIPWISE_GLOBE_API__?: {
      setTarget: (t: GlobeTarget) => void;
      snapTo: (t: GlobeTarget) => void;
      snapToProgress: (p: number) => void;
      getSnapshot: () => GlideSnapshot;
      applyTuning: (partial: Partial<LandingTuningConfig>) => void;
      resetTuning: () => void;
    };
  }
}

const GLOBE_RADIUS = 2.2;
const JAPAN_FUJI_LAT = 35.3606;
const JAPAN_FUJI_LON = 138.7274;
const TOKYO_LAT = 35.6762;
const TOKYO_LON = 139.6503;
const APPROACH_ORIGIN_LAT = 22.8;
const APPROACH_ORIGIN_LON = 120.8;

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace(/[^0-9a-fA-F]/g, "");
  const full =
    clean.length === 3
      ? clean
          .split("")
          .map((c) => c + c)
          .join("")
      : clean.padEnd(6, "0").slice(0, 6);
  const n = parseInt(full, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function rgbFromChannels(r: number, g: number, b: number, alpha = 1): string {
  const fn = alpha >= 1 ? "rgb" : "rgba";
  return alpha >= 1 ? `${fn}(${r}, ${g}, ${b})` : `${fn}(${r}, ${g}, ${b}, ${alpha})`;
}

function rgbString(hex: string, alpha = 1): string {
  const [r, g, b] = hexToRgb(hex);
  return rgbFromChannels(r, g, b, alpha);
}

/**
 * Matches THREE.SphereGeometry vertex & equirectangular UV coordinates identically
 * so canvas coastlines, 3D raised polygons, and surface markers align seamlessly.
 */
function latLonToVec3(latDeg: number, lonDeg: number, radius: number): THREE.Vector3 {
  const phi = ((lonDeg + 180) / 360) * Math.PI * 2;
  const theta = ((90 - latDeg) / 180) * Math.PI;
  return new THREE.Vector3(
    -radius * Math.cos(phi) * Math.sin(theta),
    radius * Math.cos(theta),
    radius * Math.sin(phi) * Math.sin(theta)
  );
}

function triangulateLonLatRing(pts: Array<[number, number]>): number[] {
  const n = pts.length;
  if (n < 3) return [];

  let signedArea = 0;
  for (let i = 0; i < n; i++) {
    const p1 = pts[i];
    const p2 = pts[(i + 1) % n];
    if (!p1 || !p2) continue;
    signedArea += p1[0] * p2[1] - p2[0] * p1[1];
  }

  const indices: number[] = [];
  if (signedArea >= 0) {
    for (let i = 0; i < n; i++) indices.push(i);
  } else {
    for (let i = n - 1; i >= 0; i--) indices.push(i);
  }

  const cross = (a: [number, number], b: [number, number], c: [number, number]) =>
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);

  const pointInTri = (
    p: [number, number],
    a: [number, number],
    b: [number, number],
    c: [number, number]
  ) => {
    const c1 = cross(a, b, p);
    const c2 = cross(b, c, p);
    const c3 = cross(c, a, p);
    return c1 >= -1e-9 && c2 >= -1e-9 && c3 >= -1e-9;
  };

  const triangles: number[] = [];
  let guard = 0;
  const maxGuard = n * n * 2;

  while (indices.length > 3 && guard < maxGuard) {
    guard++;
    let earFound = false;
    const len = indices.length;

    for (let i = 0; i < len; i++) {
      const iPrev = indices[(i - 1 + len) % len]!;
      const iCurr = indices[i]!;
      const iNext = indices[(i + 1) % len]!;
      const a = pts[iPrev]!;
      const b = pts[iCurr]!;
      const c = pts[iNext]!;

      if (cross(a, b, c) <= 1e-10) continue;

      let containsAny = false;
      for (let j = 0; j < len; j++) {
        const idx = indices[j]!;
        if (idx === iPrev || idx === iCurr || idx === iNext) continue;
        if (pointInTri(pts[idx]!, a, b, c)) {
          containsAny = true;
          break;
        }
      }

      if (!containsAny) {
        triangles.push(iPrev, iCurr, iNext);
        indices.splice(i, 1);
        earFound = true;
        break;
      }
    }

    if (!earFound) {
      triangles.push(indices[0]!, indices[1]!, indices[2]!);
      indices.splice(1, 1);
    }
  }

  if (indices.length === 3) {
    triangles.push(indices[0]!, indices[1]!, indices[2]!);
  }

  return triangles;
}

function decodeFlatRing(flat: number[], scale: number): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  for (let i = 0; i + 1 < flat.length; i += 2) {
    out.push([flat[i]! / scale, flat[i + 1]! / scale]);
  }
  if (out.length > 2) {
    const first = out[0]!;
    const last = out[out.length - 1]!;
    if (Math.abs(first[0] - last[0]) < 1e-4 && Math.abs(first[1] - last[1]) < 1e-4) {
      out.pop();
    }
  }
  return out;
}

function buildGlobeAlbedoCanvas(
  dataset: LandDataset,
  skyHex: string,
  sandHex: string,
  width = 2048,
  height = 1024
): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return canvas;

  const oceanGrad = ctx.createLinearGradient(0, 0, 0, height);
  const [sr, sg, sb] = hexToRgb(skyHex);
  const polarTint = rgbFromChannels(
    Math.min(255, sr + 18),
    Math.min(255, sg + 15),
    Math.min(255, sb + 12)
  );
  const deepTint = rgbFromChannels(
    Math.max(0, sr - 12),
    Math.max(0, sg - 8),
    Math.max(0, sb - 4)
  );
  oceanGrad.addColorStop(0.0, polarTint);
  oceanGrad.addColorStop(0.24, skyHex);
  oceanGrad.addColorStop(0.52, deepTint);
  oceanGrad.addColorStop(0.78, skyHex);
  oceanGrad.addColorStop(1.0, polarTint);
  ctx.fillStyle = oceanGrad;
  ctx.fillRect(0, 0, width, height);

  // Subtle cartographic 15-degree graticule hairlines
  ctx.strokeStyle = rgbString(LANDING_SCENE_COLORS.graticuleInk, 0.22);
  ctx.lineWidth = 1;
  for (let lon = -180; lon <= 180; lon += 15) {
    const x = ((lon + 180) / 360) * width;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
  }
  for (let lat = -75; lat <= 75; lat += 15) {
    const y = ((90 - lat) / 180) * height;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }

  ctx.strokeStyle = rgbString(LANDING_SCENE_COLORS.graticuleInk, 0.36);
  ctx.lineWidth = 1.25;
  ctx.beginPath();
  ctx.moveTo(0, height * 0.5);
  ctx.lineTo(width, height * 0.5);
  ctx.stroke();

  const traceRing = (flat: number[], scale: number) => {
    if (flat.length < 6) return;
    ctx.beginPath();
    let prevLon = flat[0]! / scale;
    const firstX = ((prevLon + 180) / 360) * width;
    const firstY = ((90 - flat[1]! / scale) / 180) * height;
    ctx.moveTo(firstX, firstY);
    for (let i = 2; i + 1 < flat.length; i += 2) {
      const lon = flat[i]! / scale;
      const lat = flat[i + 1]! / scale;
      const x = ((lon + 180) / 360) * width;
      const y = ((90 - lat) / 180) * height;
      if (Math.abs(lon - prevLon) > 180) {
        ctx.moveTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
      prevLon = lon;
    }
    ctx.closePath();
  };

  ctx.save();
  ctx.shadowColor = rgbString(LANDING_SCENE_COLORS.ink, 0.22);
  ctx.shadowBlur = 5;
  ctx.shadowOffsetX = 2.2;
  ctx.shadowOffsetY = 2.8;
  ctx.fillStyle = sandHex;
  for (const ring of dataset.world) {
    traceRing(ring, dataset.worldScale);
    ctx.fill();
  }
  ctx.restore();

  ctx.strokeStyle = rgbString(LANDING_SCENE_COLORS.japanCoastInk, 0.34);
  ctx.lineWidth = 1.1;
  ctx.lineJoin = "round";
  for (const ring of dataset.world) {
    traceRing(ring, dataset.worldScale);
    ctx.stroke();
  }

  ctx.save();
  ctx.shadowColor = rgbString(LANDING_SCENE_COLORS.ink, 0.28);
  ctx.shadowBlur = 6;
  ctx.shadowOffsetX = 1.8;
  ctx.shadowOffsetY = 2.2;
  ctx.fillStyle = LANDING_SCENE_COLORS.japanReliefTint;
  for (const ring of dataset.japan) {
    traceRing(ring, dataset.japanScale);
    ctx.fill();
  }
  ctx.restore();

  return canvas;
}

function buildPaperBumpCanvas(
  dataset: LandDataset,
  width = 1024,
  height = 512
): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return canvas;

  const imgData = ctx.createImageData(width, height);
  const data = imgData.data;
  let seed = 13379;
  for (let i = 0; i < data.length; i += 4) {
    seed = (seed * 16807) % 2147483647;
    const grain = 92 + ((seed & 15) - 7);
    data[i] = grain;
    data[i + 1] = grain;
    data[i + 2] = grain;
    data[i + 3] = 255;
  }
  ctx.putImageData(imgData, 0, 0);

  ctx.fillStyle = rgbFromChannels(208, 208, 208);
  for (const ring of dataset.world) {
    if (ring.length < 6) continue;
    ctx.beginPath();
    let prevLon = ring[0]! / dataset.worldScale;
    ctx.moveTo(
      ((prevLon + 180) / 360) * width,
      ((90 - ring[1]! / dataset.worldScale) / 180) * height
    );
    for (let i = 2; i + 1 < ring.length; i += 2) {
      const lon = ring[i]! / dataset.worldScale;
      const lat = ring[i + 1]! / dataset.worldScale;
      const x = ((lon + 180) / 360) * width;
      const y = ((90 - lat) / 180) * height;
      if (Math.abs(lon - prevLon) > 180) {
        ctx.moveTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
      prevLon = lon;
    }
    ctx.closePath();
    ctx.fill();
  }

  return canvas;
}

function buildJapanReliefGroup(
  dataset: LandDataset,
  sandColor: string
): {
  group: THREE.Group;
  reliefMaterial: THREE.MeshStandardMaterial;
  edgeMaterial: THREE.LineBasicMaterial;
} {
  const group = new THREE.Group();
  const topRadius = GLOBE_RADIUS + 0.017;
  const baseRadius = GLOBE_RADIUS - 0.005;

  const positions: number[] = [];
  const normals: number[] = [];
  const edgePositions: number[] = [];

  for (const flat of dataset.japan) {
    const pts = decodeFlatRing(flat, dataset.japanScale);
    if (pts.length < 5) continue;

    let minLon = Infinity;
    let maxLon = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;
    for (const [lon, lat] of pts) {
      if (lon < minLon) minLon = lon;
      if (lon > maxLon) maxLon = lon;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }
    if (maxLon - minLon < 0.28 && maxLat - minLat < 0.28) continue;

    const tris = triangulateLonLatRing(pts);
    const topVerts = pts.map(([lon, lat]) => latLonToVec3(lat, lon, topRadius));
    const baseVerts = pts.map(([lon, lat]) => latLonToVec3(lat, lon, baseRadius));
    const edgeVerts = pts.map(([lon, lat]) => latLonToVec3(lat, lon, topRadius + 0.0018));

    for (let i = 0; i + 2 < tris.length; i += 3) {
      const v0 = topVerts[tris[i]!]!;
      const v1 = topVerts[tris[i + 1]!]!;
      const v2 = topVerts[tris[i + 2]!]!;

      const e1 = new THREE.Vector3().subVectors(v1, v0);
      const e2 = new THREE.Vector3().subVectors(v2, v0);
      const faceNormal = new THREE.Vector3().crossVectors(e1, e2);
      const radial = v0.clone().add(v1).add(v2);

      const ordered = faceNormal.dot(radial) >= 0 ? [v0, v1, v2] : [v0, v2, v1];
      for (const v of ordered) {
        const n = v.clone().normalize();
        positions.push(v.x, v.y, v.z);
        normals.push(n.x, n.y, n.z);
      }
    }

    for (let i = 0; i < pts.length; i++) {
      const j = (i + 1) % pts.length;
      const t0 = topVerts[i]!;
      const t1 = topVerts[j]!;
      const b0 = baseVerts[i]!;
      const b1 = baseVerts[j]!;

      const sideE1 = new THREE.Vector3().subVectors(t1, t0);
      const sideE2 = new THREE.Vector3().subVectors(b0, t0);
      const sideN = new THREE.Vector3().crossVectors(sideE1, sideE2).normalize();

      positions.push(t0.x, t0.y, t0.z, b0.x, b0.y, b0.z, t1.x, t1.y, t1.z);
      normals.push(sideN.x, sideN.y, sideN.z, sideN.x, sideN.y, sideN.z, sideN.x, sideN.y, sideN.z);

      positions.push(t1.x, t1.y, t1.z, b0.x, b0.y, b0.z, b1.x, b1.y, b1.z);
      normals.push(sideN.x, sideN.y, sideN.z, sideN.x, sideN.y, sideN.z, sideN.x, sideN.y, sideN.z);

      const e0 = edgeVerts[i]!;
      const e1v = edgeVerts[j]!;
      edgePositions.push(e0.x, e0.y, e0.z, e1v.x, e1v.y, e1v.z);
    }
  }

  const reliefGeo = new THREE.BufferGeometry();
  reliefGeo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  reliefGeo.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  reliefGeo.computeBoundingSphere();

  const reliefColor = new THREE.Color(sandColor).lerp(
    new THREE.Color(LANDING_SCENE_COLORS.cloudHalo),
    0.16
  );
  const reliefMaterial = new THREE.MeshStandardMaterial({
    color: reliefColor,
    roughness: 0.92,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });

  const reliefMesh = new THREE.Mesh(reliefGeo, reliefMaterial);
  reliefMesh.castShadow = true;
  reliefMesh.receiveShadow = true;
  group.add(reliefMesh);

  const edgeGeo = new THREE.BufferGeometry();
  edgeGeo.setAttribute("position", new THREE.Float32BufferAttribute(edgePositions, 3));
  const edgeMaterial = new THREE.LineBasicMaterial({
    color: new THREE.Color(LANDING_SCENE_COLORS.japanCoastInk),
    transparent: true,
    opacity: 0.45,
  });
  group.add(new THREE.LineSegments(edgeGeo, edgeMaterial));

  return { group, reliefMaterial, edgeMaterial };
}

/**
 * Lacquer-red survey mark, hairline coastal contour rings, and a two-weight
 * reversible ink route line (slender ribbon on globe -> razor hairline at close range).
 */
function buildJapanMarkersAndArc(accentColor: string): {
  group: THREE.Group;
  arcTubeGeo: THREE.TubeGeometry;
  arcTotalIndices: number;
  arcTubeMat: THREE.MeshBasicMaterial;
  arcHairlineGeo: THREE.BufferGeometry;
  arcHairlineTotalVerts: number;
  arcHairlineMat: THREE.LineBasicMaterial;
  markerMaterial: THREE.MeshBasicMaterial;
  ringMaterial: THREE.MeshBasicMaterial;
  contourMaterials: THREE.MeshBasicMaterial[];
} {
  const group = new THREE.Group();
  const accent = new THREE.Color(accentColor);

  const orientOnSurface = (obj: THREE.Object3D, lat: number, lon: number, radius: number) => {
    const pos = latLonToVec3(lat, lon, radius);
    obj.position.copy(pos);
    const normal = pos.clone().normalize();
    obj.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), normal);
  };

  const markerMaterial = new THREE.MeshBasicMaterial({
    color: accent,
    transparent: true,
    opacity: 1,
  });
  const dotMesh = new THREE.Mesh(new THREE.CircleGeometry(0.015, 32), markerMaterial);
  orientOnSurface(dotMesh, JAPAN_FUJI_LAT, JAPAN_FUJI_LON, GLOBE_RADIUS + 0.0225);
  group.add(dotMesh);

  const ringMaterial = new THREE.MeshBasicMaterial({
    color: accent,
    transparent: true,
    opacity: 0.82,
    side: THREE.DoubleSide,
  });
  const outerRing = new THREE.Mesh(new THREE.RingGeometry(0.026, 0.031, 48), ringMaterial);
  orientOnSurface(outerRing, JAPAN_FUJI_LAT, JAPAN_FUJI_LON, GLOBE_RADIUS + 0.022);
  group.add(outerRing);

  const tokyoDot = new THREE.Mesh(
    new THREE.CircleGeometry(0.0075, 24),
    new THREE.MeshBasicMaterial({
      color: new THREE.Color(LANDING_SCENE_COLORS.ink),
      transparent: true,
      opacity: 0.68,
    })
  );
  orientOnSurface(tokyoDot, TOKYO_LAT, TOKYO_LON, GLOBE_RADIUS + 0.022);
  group.add(tokyoDot);

  // Open pale-chalk contour hairlines around Suruga Bay / Fuji
  const contourMaterials: THREE.MeshBasicMaterial[] = [];
  const contourSpecs = [
    { inner: 0.052, outer: 0.0545, lift: 0.0215, maxOp: 0.52 },
    { inner: 0.088, outer: 0.0902, lift: 0.0205, maxOp: 0.38 },
    { inner: 0.128, outer: 0.130, lift: 0.0195, maxOp: 0.25 },
  ];
  for (const spec of contourSpecs) {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(LANDING_SCENE_COLORS.cloudHalo),
      transparent: true,
      opacity: 0.0,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    mat.userData.maxOp = spec.maxOp;
    contourMaterials.push(mat);
    const ring = new THREE.Mesh(new THREE.RingGeometry(spec.inner, spec.outer, 64), mat);
    orientOnSurface(ring, JAPAN_FUJI_LAT, JAPAN_FUJI_LON, GLOBE_RADIUS + spec.lift);
    group.add(ring);
  }

  // Curved ink route arc: slender tube for globe scale + fine 1px hairline for close coastal scale
  const startVec = latLonToVec3(APPROACH_ORIGIN_LAT, APPROACH_ORIGIN_LON, GLOBE_RADIUS + 0.012);
  const endVec = latLonToVec3(JAPAN_FUJI_LAT, JAPAN_FUJI_LON, GLOBE_RADIUS + 0.0225);
  const arcPoints: THREE.Vector3[] = [];
  const steps = 72;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const dir = startVec.clone().lerp(endVec, t).normalize();
    const arch = Math.sin(t * Math.PI) * 0.068;
    const r = GLOBE_RADIUS + 0.013 + arch + t * 0.0095;
    arcPoints.push(dir.multiplyScalar(r));
  }
  const curve = new THREE.CatmullRomCurve3(arcPoints);
  const arcTubeGeo = new THREE.TubeGeometry(curve, 72, 0.003, 8, false);
  const arcTotalIndices = arcTubeGeo.index ? arcTubeGeo.index.count : 0;
  arcTubeGeo.setDrawRange(0, 0);

  const arcTubeMat = new THREE.MeshBasicMaterial({
    color: accent,
    transparent: true,
    opacity: 0.92,
  });
  group.add(new THREE.Mesh(arcTubeGeo, arcTubeMat));

  const hairlineSamples = curve.getPoints(96);
  const arcHairlineGeo = new THREE.BufferGeometry().setFromPoints(hairlineSamples);
  const arcHairlineTotalVerts = hairlineSamples.length;
  arcHairlineGeo.setDrawRange(0, 0);
  const arcHairlineMat = new THREE.LineBasicMaterial({
    color: accent,
    transparent: true,
    opacity: 0.0,
  });
  group.add(new THREE.Line(arcHairlineGeo, arcHairlineMat));

  return {
    group,
    arcTubeGeo,
    arcTotalIndices,
    arcTubeMat,
    arcHairlineGeo,
    arcHairlineTotalVerts,
    arcHairlineMat,
    markerMaterial,
    ringMaterial,
    contourMaterials,
  };
}

function buildDaylightRim(skyColor: string): {
  mesh: THREE.Mesh;
  uniforms: { uColor: { value: THREE.Color }; uIntensity: { value: number } };
} {
  const uniforms = {
    uColor: { value: new THREE.Color(skyColor) },
    uIntensity: { value: 0.22 },
  };
  const mat = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    side: THREE.BackSide,
    vertexShader: `
      varying vec3 vNormal;
      varying vec3 vViewDir;
      void main() {
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        vNormal = normalize(normalMatrix * normal);
        vViewDir = normalize(-mvPos.xyz);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: `
      uniform vec3 uColor;
      uniform float uIntensity;
      varying vec3 vNormal;
      varying vec3 vViewDir;
      void main() {
        float rim = pow(clamp(1.0 + dot(vNormal, vViewDir), 0.0, 1.0), 3.4);
        gl_FragColor = vec4(uColor, rim * uIntensity);
      }
    `,
  });
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(GLOBE_RADIUS * 1.032, 48, 32), mat);
  return { mesh, uniforms };
}

export class JapanGlobeScene {
  private container: HTMLElement;
  private renderer: THREE.WebGLRenderer;
  private globeScene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private globeGroup: THREE.Group;
  private keyLight: THREE.DirectionalLight;
  private hemiLight: THREE.HemisphereLight;
  private fillLight: THREE.DirectionalLight;
  private oceanMesh: THREE.Mesh;
  private oceanMat: THREE.MeshStandardMaterial;
  private oceanTexture: THREE.CanvasTexture | null = null;
  private bumpTexture: THREE.CanvasTexture | null = null;
  private rimUniforms: { uColor: { value: THREE.Color }; uIntensity: { value: number } };

  private japanReliefGroup: THREE.Group | null = null;
  private japanReliefMat: THREE.MeshStandardMaterial | null = null;
  private japanEdgeMat: THREE.LineBasicMaterial | null = null;
  private markerGroup: THREE.Group | null = null;
  private arcTubeGeo: THREE.TubeGeometry | null = null;
  private arcTotalIndices = 0;
  private arcTubeMat: THREE.MeshBasicMaterial | null = null;
  private arcHairlineGeo: THREE.BufferGeometry | null = null;
  private arcHairlineTotalVerts = 0;
  private arcHairlineMat: THREE.LineBasicMaterial | null = null;
  private markerMat: THREE.MeshBasicMaterial | null = null;
  private ringMat: THREE.MeshBasicMaterial | null = null;
  private contourMats: THREE.MeshBasicMaterial[] = [];

  private dataset: LandDataset | null = null;
  private config: LandingTuningConfig;
  private controller: ReversibleGlideController;
  private listeners = new Set<(snap: GlideSnapshot) => void>();

  private rafId: number | null = null;
  private lastRafMs = 0;
  private disposed = false;
  private isOffscreen = false;
  private isTabHidden = false;
  private isContextLost = false;
  private isDesktop = true;
  private onContextLossCallback?: () => void;

  // Performance, cold/warm separation & seam peak telemetry
  private dpr = 1;
  private shadowsEnabled = true;
  private glideCount = 0;
  private totalFramesRendered = 0;
  private idleFramesAfterSettle = 0;
  private movingFrameTimesMs: number[] = [];
  private firstGlideFrameTimesMs: number[] = [];
  private warmGlideFrameTimesMs: number[] = [];
  private seamPeakFrameMs: number | null = null;
  private slowFrameStreak = 0;
  private lastEmittedStateKey = "";
  private activeSpace: "globe" | "lakeshore" = "globe";

  private japanWorldDir = new THREE.Vector3(0.18, 0.56, 0.81).normalize();
  private globeCenter = new THREE.Vector3(0.56, 0.04, 0);

  // Pre-allocated scratch vectors to eliminate per-frame GC during 120Hz glides
  private readonly _japanSurface = new THREE.Vector3();
  private readonly _pos0 = new THREE.Vector3();
  private readonly _look0 = new THREE.Vector3();
  private readonly _ctrlPos1 = new THREE.Vector3();
  private readonly _ctrlLook1 = new THREE.Vector3();
  private readonly _ctrlPos2 = new THREE.Vector3();
  private readonly _ctrlLook2 = new THREE.Vector3();
  private readonly _posCoast = new THREE.Vector3();
  private readonly _lookCoast = new THREE.Vector3();
  private readonly _camPos = new THREE.Vector3();
  private readonly _camLook = new THREE.Vector3();
  private cachedP95FrameMs: number | null = null;
  private cachedFpsP95: number | null = null;

  private resizeObserver: ResizeObserver;
  private intersectionObserver: IntersectionObserver;
  private handleVisibilityChange: () => void;
  private handleContextLost: (e: Event) => void;
  private handleContextRestored: () => void;

  constructor(
    container: HTMLElement,
    initialConfig: LandingTuningConfig = OPTION_A_PRESET,
    onContextLoss?: () => void
  ) {
    this.container = container;
    this.config = { ...initialConfig };
    this.onContextLossCallback = onContextLoss;
    this.controller = new ReversibleGlideController({
      durationSec: this.config.durationSec,
      decelPower: this.config.decelPower,
      accelSoftness: this.config.accelSoftness,
    });

    const width = Math.max(container.clientWidth, 320);
    const height = Math.max(container.clientHeight, 200);
    this.isDesktop = width >= 640;

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
      preserveDrawingBuffer: false,
    });
    this.dpr = Math.min(window.devicePixelRatio || 1, this.isDesktop ? 1.75 : 1.5);
    this.renderer.setPixelRatio(this.dpr);
    this.renderer.setSize(width, height, false);
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.renderer.toneMappingExposure = 1.02;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    // Static architectural shadows are baked once during warmup & on tuning changes (0 ms/frame during glide)
    this.renderer.shadowMap.autoUpdate = false;
    this.renderer.shadowMap.needsUpdate = true;
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.autoClear = false;
    container.appendChild(this.renderer.domElement);

    // 1. Globe coordinate space (laptop-only 1440x900 desktop camera; far=260 covers Mount Fuji skirt)
    this.globeScene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 260);
    this.camera.up.set(0, 1, 0);

    this.hemiLight = new THREE.HemisphereLight(
      new THREE.Color(this.config.skyColor),
      new THREE.Color(this.config.sandColor),
      1.38
    );
    this.globeScene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(this.computeKeyLightColor(), 1.95);
    this.keyLight.position.set(-4.8, 6.2, 6.0);
    this.keyLight.castShadow = true;
    const shadowSize = this.isDesktop ? 1024 : 512;
    this.keyLight.shadow.mapSize.set(shadowSize, shadowSize);
    this.keyLight.shadow.camera.near = 1.0;
    this.keyLight.shadow.camera.far = 18.0;
    this.keyLight.shadow.camera.left = -3.1;
    this.keyLight.shadow.camera.right = 3.1;
    this.keyLight.shadow.camera.top = 3.1;
    this.keyLight.shadow.camera.bottom = -3.1;
    this.keyLight.shadow.bias = -0.0005;
    this.keyLight.shadow.normalBias = 0.022;
    this.keyLight.shadow.radius = 2.6;
    this.globeScene.add(this.keyLight);

    this.fillLight = new THREE.DirectionalLight(
      new THREE.Color(LANDING_SCENE_COLORS.warmFillLight),
      0.78
    );
    this.fillLight.position.set(5.4, -0.8, 4.2);
    this.globeScene.add(this.fillLight);

    this.globeGroup = new THREE.Group();
    const rawJapan = latLonToVec3(JAPAN_FUJI_LAT, JAPAN_FUJI_LON, 1);
    const rotToFrontZ = Math.atan2(-rawJapan.x, rawJapan.z);
    this.globeGroup.rotation.y = rotToFrontZ + 0.16;
    this.globeGroup.rotation.z = -0.085;
    this.updateGlobeLayout();
    this.globeScene.add(this.globeGroup);

    this.globeGroup.updateMatrixWorld(true);
    const localJ = latLonToVec3(JAPAN_FUJI_LAT, JAPAN_FUJI_LON, GLOBE_RADIUS);
    const worldJ = localJ.clone().applyMatrix4(this.globeGroup.matrixWorld).sub(this.globeCenter);
    this.japanWorldDir = worldJ.normalize();

    this.oceanMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(this.config.skyColor),
      roughness: 0.9,
      metalness: 0.0,
      bumpScale: 0.026,
    });
    this.oceanMesh = new THREE.Mesh(
      new THREE.SphereGeometry(GLOBE_RADIUS, 88, 56),
      this.oceanMat
    );
    this.oceanMesh.receiveShadow = true;
    this.oceanMesh.castShadow = false;
    this.globeGroup.add(this.oceanMesh);

    const rim = buildDaylightRim(this.config.skyColor);
    this.rimUniforms = rim.uniforms;
    this.globeGroup.add(rim.mesh);

    // 4. Lifecycle observers
    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(container);

    this.intersectionObserver = new IntersectionObserver(
      (entries) => {
        const visible = entries.some((e) => e.isIntersecting);
        this.isOffscreen = !visible;
        if (this.isOffscreen) {
          this.stopLoop();
        } else if (this.controller.getSnapshot().isMoving) {
          this.ensureLoop();
        } else {
          this.renderOnce(false);
        }
      },
      { threshold: 0.02 }
    );
    this.intersectionObserver.observe(container);

    this.handleVisibilityChange = () => {
      this.isTabHidden = document.hidden;
      if (this.isTabHidden) {
        this.stopLoop();
      } else if (this.controller.getSnapshot().isMoving && !this.isOffscreen) {
        this.lastRafMs = performance.now();
        this.ensureLoop();
      }
    };
    document.addEventListener("visibilitychange", this.handleVisibilityChange);

    this.handleContextLost = (e: Event) => {
      e.preventDefault();
      this.isContextLost = true;
      this.stopLoop();
      this.syncDiagnostics();
      this.onContextLossCallback?.();
    };
    this.handleContextRestored = () => {
      this.isContextLost = false;
      this.renderOnce(false);
    };
    this.renderer.domElement.addEventListener("webglcontextlost", this.handleContextLost);
    this.renderer.domElement.addEventListener("webglcontextrestored", this.handleContextRestored);

    window.__TRIPWISE_GLOBE_API__ = {
      setTarget: (t: GlobeTarget) => this.setTarget(t),
      snapTo: (t: GlobeTarget) => this.snapTo(t),
      snapToProgress: (p: number) => this.snapToProgress(p),
      getSnapshot: () => this.getSnapshot(),
      applyTuning: (partial) => this.applyTuning(partial),
      resetTuning: () => this.resetTuning(),
    };

    this.applySceneState(0);
    this.syncDiagnostics();
  }

  public async loadGeography(): Promise<void> {
    const resp = await fetch("/globe/ne-land-50m.json");
    if (!resp.ok) throw new Error(`Failed to load Natural Earth polygons (${resp.status})`);
    const dataset = (await resp.json()) as LandDataset;
    if (this.disposed) return;

    this.dataset = dataset;
    this.rebuildOceanTextures();

    const relief = buildJapanReliefGroup(dataset, this.config.sandColor);
    this.japanReliefGroup = relief.group;
    this.japanReliefMat = relief.reliefMaterial;
    this.japanEdgeMat = relief.edgeMaterial;
    this.globeGroup.add(relief.group);

    const markers = buildJapanMarkersAndArc(this.config.accentColor);
    this.markerGroup = markers.group;
    this.arcTubeGeo = markers.arcTubeGeo;
    this.arcTotalIndices = markers.arcTotalIndices;
    this.arcTubeMat = markers.arcTubeMat;
    this.arcHairlineGeo = markers.arcHairlineGeo;
    this.arcHairlineTotalVerts = markers.arcHairlineTotalVerts;
    this.arcHairlineMat = markers.arcHairlineMat;
    this.markerMat = markers.markerMaterial;
    this.ringMat = markers.ringMaterial;
    this.contourMats = markers.contourMaterials;
    this.globeGroup.add(markers.group);

    // Warm up the globe route arc + hairline pipelines (non-zero drawRange)
    this.applySceneState(0.32);
    this.renderer.shadowMap.needsUpdate = true;
    this.renderer.clear();
    this.renderer.render(this.globeScene, this.camera);

    // Restore opening pose, bake opening shadow map, and present frame 0
    this.applySceneState(this.controller.getSnapshot().progress);
    this.renderer.shadowMap.needsUpdate = true;
    this.renderOnce(false);
  }

  private computeKeyLightColor(): THREE.Color {
    const cool = new THREE.Color(LANDING_SCENE_COLORS.coolDaylight);
    const warm = new THREE.Color(LANDING_SCENE_COLORS.warmMorningLight);
    return cool.lerp(warm, Math.max(0, Math.min(1, this.config.lightWarmth)));
  }

  private updateGlobeLayout(): void {
    this.globeCenter.set(this.isDesktop ? 0.56 : 0.0, this.isDesktop ? 0.04 : 0.0, 0);
    this.globeGroup.position.copy(this.globeCenter);
  }

  private rebuildOceanTextures(): void {
    if (!this.dataset) return;

    const albedoCanvas = buildGlobeAlbedoCanvas(
      this.dataset,
      this.config.skyColor,
      this.config.sandColor
    );
    const nextAlbedo = new THREE.CanvasTexture(albedoCanvas);
    nextAlbedo.colorSpace = THREE.SRGBColorSpace;
    nextAlbedo.anisotropy = Math.min(4, this.renderer.capabilities.getMaxAnisotropy());
    nextAlbedo.needsUpdate = true;

    if (this.oceanTexture) this.oceanTexture.dispose();
    this.oceanTexture = nextAlbedo;
    this.oceanMat.color.setHex(0xffffff);
    this.oceanMat.map = nextAlbedo;

    if (!this.bumpTexture) {
      const bumpCanvas = buildPaperBumpCanvas(this.dataset);
      const nextBump = new THREE.CanvasTexture(bumpCanvas);
      nextBump.needsUpdate = true;
      this.bumpTexture = nextBump;
      this.oceanMat.bumpMap = nextBump;
    }

    this.oceanMat.needsUpdate = true;
  }

  /** The stage's GSAP timeline controls a globe-only camera glide. */
  private applySceneState(p: number): void {
      const gT = Math.max(0, Math.min(0.48, p * 0.48));
      const dirJ = this.japanWorldDir;
      const center = this.globeCenter;
      const japanSurface = this._japanSurface
        .copy(dirJ)
        .multiplyScalar(GLOBE_RADIUS)
        .add(center);

      // Phone opens closer and aimed subtly toward Japan so Japan reads boldly at 390px
      const distScale = this.isDesktop ? 1.06 : 0.78;

      const pos0 = this.isDesktop
        ? this._pos0.set(-0.92 * distScale, 1.98 * distScale, 7.12 * distScale).add(center)
        : this._pos0.set(-0.36 * distScale, 2.24 * distScale, 6.45 * distScale).add(center);

      const look0 = this.isDesktop
        ? this._look0.set(-0.34, 0.02, 0.0).add(center)
        : this._look0.copy(dirJ).multiplyScalar(GLOBE_RADIUS * 0.34).add(center);

      // Shot 2 control (Find Japan)
      const ctrlPos1 = this._ctrlPos1
        .set(0.42 * distScale, 2.38 * distScale, 5.1 * distScale)
        .add(center);
      const ctrlLook1 = this._ctrlLook1
        .copy(dirJ)
        .multiplyScalar(GLOBE_RADIUS * 0.65)
        .add(center);

      // Shot 3 approach control (align shoreline lower-left -> upper-right)
      const ctrlPos2 = this._ctrlPos2
        .set(0.54 * distScale, 0.56 * distScale, 1.92 * distScale)
        .add(japanSurface);
      const ctrlLook2 = this._ctrlLook2.set(-0.07, 0.04, 0.0).add(japanSurface);

      // Close coastal seam pose (gT = 1 -> p = 0.60): low bearing skimming Honshu's Pacific shoreline
      const posCoast = this._posCoast
        .set(0.32 * distScale, -0.22 * distScale, 0.84 * distScale)
        .add(japanSurface);
      const lookCoast = this._lookCoast.set(-0.08, 0.02, 0.0).add(japanSurface);

      const omt = 1 - gT;
      const w0 = omt * omt * omt;
      const w1 = 3 * omt * omt * gT;
      const w2 = 3 * omt * gT * gT;
      const w3 = gT * gT * gT;

      const camPos = this._camPos
        .set(0, 0, 0)
        .addScaledVector(pos0, w0)
        .addScaledVector(ctrlPos1, w1)
        .addScaledVector(ctrlPos2, w2)
        .addScaledVector(posCoast, w3);

      const camLook = this._camLook
        .set(0, 0, 0)
        .addScaledVector(look0, w0)
        .addScaledVector(ctrlLook1, w1)
        .addScaledVector(ctrlLook2, w2)
        .addScaledVector(lookCoast, w3);

      this.camera.position.copy(camPos);
      this.camera.up.set(0, 1, 0);
      this.camera.lookAt(camLook);

      const baseFov = this.isDesktop ? 36 : 36;
      const seamFov = this.isDesktop ? 31 : 33;
      const nextFov = THREE.MathUtils.lerp(baseFov, seamFov, smoothstep(0.15, 1.0, gT));
      if (Math.abs(this.camera.fov - nextFov) > 0.01) {
        this.camera.fov = nextFov;
        this.camera.updateProjectionMatrix();
      }

      // Reduce raised coastline thickness smoothly at close range (recesses proud height from +0.017 -> +0.0055)
      const closeRefine = smoothstep(0.36, 0.92, gT);
      const reliefScale = THREE.MathUtils.lerp(1.0, 0.9946, closeRefine);
      if (this.japanReliefGroup) {
        this.japanReliefGroup.scale.setScalar(reliefScale);
      }
      if (this.markerGroup) {
        this.markerGroup.scale.setScalar(reliefScale);
      }
      if (this.japanEdgeMat) {
        this.japanEdgeMat.opacity = THREE.MathUtils.lerp(0.45, 0.24, closeRefine);
      }

      // Draw route line on globe, then refine from slender tube into fine 1px hairline at close range
      const lineDraw = smoothstep(0.04, 0.56, gT);
      if (this.arcTubeGeo && this.arcTotalIndices > 0) {
        this.arcTubeGeo.setDrawRange(0, Math.floor(lineDraw * this.arcTotalIndices));
      }
      if (this.arcHairlineGeo && this.arcHairlineTotalVerts > 0) {
        this.arcHairlineGeo.setDrawRange(0, Math.floor(lineDraw * this.arcHairlineTotalVerts));
      }
      const lineFadeThin = smoothstep(0.52, 0.88, gT);
      if (this.arcTubeMat) {
        this.arcTubeMat.opacity = 0.92 * (1 - lineFadeThin);
      }
      if (this.arcHairlineMat) {
        const hairlinePeak = smoothstep(0.42, 0.65, gT) * (1 - smoothstep(0.84, 0.99, gT));
        this.arcHairlineMat.opacity = hairlinePeak * 0.72;
      }
      if (this.markerMat && this.ringMat) {
        const markFade = 1 - smoothstep(0.76, 0.98, gT);
        this.markerMat.opacity = markFade;
        this.ringMat.opacity = 0.82 * markFade;
      }

      const contourBlend = smoothstep(0.42, 0.84, gT) * (1 - smoothstep(0.86, 1.0, gT));
      for (const mat of this.contourMats) {
        const maxOp = typeof mat.userData.maxOp === "number" ? mat.userData.maxOp : 0.45;
        mat.opacity = contourBlend * maxOp;
      }

      this.rimUniforms.uIntensity.value = THREE.MathUtils.lerp(0.2, 0.36, smoothstep(0.45, 1.0, gT));
  }

  public setTarget(target: GlobeTarget): void {
    const started = this.controller.setTarget(target);
    if (started) {
      this.glideCount++;
      this.movingFrameTimesMs = [];
      this.slowFrameStreak = 0;
      this.idleFramesAfterSettle = 0;
      this.emitIfChanged(true);
      this.ensureLoop();
    }
  }

  public snapTo(target: GlobeTarget): void {
    this.stopLoop();
    this.controller.snapTo(target);
    this.applySceneState(target);
    this.renderOnce(false);
    this.emitIfChanged(true);
  }

  public snapToProgress(progress: number): void {
    this.stopLoop();
    this.controller.snapToProgress(progress);
    this.applySceneState(progress);
    this.renderOnce(false);
    this.emitIfChanged(true);
  }

  public getSnapshot(): GlideSnapshot {
    return this.controller.getSnapshot();
  }

  public subscribe(listener: (snap: GlideSnapshot) => void): () => void {
    this.listeners.add(listener);
    listener(this.controller.getSnapshot());
    return () => {
      this.listeners.delete(listener);
    };
  }

  public applyTuning(partial: Partial<LandingTuningConfig>): void {
    const prevSky = this.config.skyColor;
    const prevSand = this.config.sandColor;
    this.config = { ...this.config, ...partial };

    this.controller.setTiming({
      durationSec: this.config.durationSec,
      decelPower: this.config.decelPower,
      accelSoftness: this.config.accelSoftness,
    });

    this.keyLight.color.copy(this.computeKeyLightColor());
    this.hemiLight.color.set(this.config.skyColor);
    this.hemiLight.groundColor.set(this.config.sandColor);
    this.rimUniforms.uColor.value.set(this.config.skyColor);


    const accent = new THREE.Color(this.config.accentColor);
    if (this.arcTubeMat) this.arcTubeMat.color.copy(accent);
    if (this.arcHairlineMat) this.arcHairlineMat.color.copy(accent);
    if (this.markerMat) this.markerMat.color.copy(accent);
    if (this.ringMat) this.ringMat.color.copy(accent);

    if (this.japanReliefMat) {
      this.japanReliefMat.color
        .set(this.config.sandColor)
        .lerp(new THREE.Color(LANDING_SCENE_COLORS.cloudHalo), 0.16);
    }

    if (this.config.skyColor !== prevSky || this.config.sandColor !== prevSand) {
      this.rebuildOceanTextures();
    }

    this.renderer.shadowMap.needsUpdate = true;

    if (!this.controller.getSnapshot().isMoving) {
      this.renderOnce(false);
    }
  }

  public resetTuning(): void {
    this.applyTuning(OPTION_A_PRESET);
  }

  private ensureLoop(): void {
    if (this.disposed || this.isOffscreen || this.isTabHidden || this.isContextLost) return;
    if (this.rafId !== null) return;
    this.lastRafMs = performance.now();
    this.rafId = requestAnimationFrame(this.tick);
    this.syncDiagnostics();
  }

  private stopLoop(): void {
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this.syncDiagnostics();
  }

  private tick = (nowMs: number): void => {
    this.rafId = null;
    if (this.disposed || this.isOffscreen || this.isTabHidden || this.isContextLost) return;

    const frameDeltaMs = Math.max(0.1, nowMs - this.lastRafMs);
    this.lastRafMs = nowMs;

    const didStep = this.controller.step(frameDeltaMs / 1000);
    const snap = this.controller.getSnapshot();

    if (didStep) {
      this.applySceneState(snap.progress);
      this.renderOnce(true, frameDeltaMs, snap.progress);
    }

    if (snap.isMoving) {
      this.emitIfChanged(false);
      this.rafId = requestAnimationFrame(this.tick);
    } else {
      this.idleFramesAfterSettle = 0;
      this.emitIfChanged(true);
      this.syncDiagnostics(true);
    }
  };

  private renderOnce(isMovingFrame: boolean, frameDeltaMs?: number, progress?: number): void {
    if (this.disposed || this.isContextLost) return;

    this.renderer.clear();
    this.renderer.render(this.globeScene, this.camera);

    this.totalFramesRendered++;

    if (isMovingFrame && frameDeltaMs !== undefined && frameDeltaMs < 250) {
      this.movingFrameTimesMs.push(frameDeltaMs);
      if (this.movingFrameTimesMs.length > 480) this.movingFrameTimesMs.shift();

      if (this.glideCount === 1) {
        this.firstGlideFrameTimesMs.push(frameDeltaMs);
      } else if (this.glideCount >= 2) {
        this.warmGlideFrameTimesMs.push(frameDeltaMs);
        if (this.warmGlideFrameTimesMs.length > 480) this.warmGlideFrameTimesMs.shift();
      }

      if (progress !== undefined && progress >= 0.48 && progress <= 0.72) {
        this.seamPeakFrameMs =
          this.seamPeakFrameMs === null
            ? Number(frameDeltaMs.toFixed(2))
            : Number(Math.max(this.seamPeakFrameMs, frameDeltaMs).toFixed(2));
      }

      const budgetMs = this.isDesktop ? 22 : 34;
      if (frameDeltaMs > budgetMs) {
        this.slowFrameStreak++;
        if (this.slowFrameStreak >= 12) {
          this.stepDownQuality();
          this.slowFrameStreak = 0;
        }
      } else {
        this.slowFrameStreak = Math.max(0, this.slowFrameStreak - 1);
      }
    }

    this.syncDiagnostics(!isMovingFrame);
  }

  private stepDownQuality(): void {
    if (this.dpr > 1.0) {
      this.dpr = Math.max(1.0, this.dpr - 0.5);
      this.renderer.setPixelRatio(this.dpr);
    } else if (this.shadowsEnabled) {
      this.shadowsEnabled = false;
      this.renderer.shadowMap.enabled = false;
      this.renderer.shadowMap.needsUpdate = true;
      this.keyLight.castShadow = false;
    }
  }

  private handleResize(): void {
    if (this.disposed) return;
    const width = Math.max(this.container.clientWidth, 280);
    const height = Math.max(this.container.clientHeight, 200);
    this.isDesktop = width >= 640;
    this.dpr = Math.min(window.devicePixelRatio || 1, this.isDesktop ? 1.75 : 1.5);
    this.renderer.setPixelRatio(this.dpr);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.updateGlobeLayout();

    this.globeGroup.updateMatrixWorld(true);
    const localJ = latLonToVec3(JAPAN_FUJI_LAT, JAPAN_FUJI_LON, GLOBE_RADIUS);
    this.japanWorldDir = localJ
      .clone()
      .applyMatrix4(this.globeGroup.matrixWorld)
      .sub(this.globeCenter)
      .normalize();

    this.applySceneState(this.controller.getSnapshot().progress);
    this.renderOnce(false);
  }

  private emitIfChanged(force: boolean): void {
    const snap = this.controller.getSnapshot();
    const stateKey = `${snap.target}:${snap.isMoving}:${snap.settledAt}:${snap.phaseLabel}:${snap.activeSpace}`;
    if (!force && stateKey === this.lastEmittedStateKey) return;
    this.lastEmittedStateKey = stateKey;
    for (const fn of this.listeners) {
      fn(snap);
    }
  }

  private syncDiagnostics(includeStats = true): void {
    const snap = this.controller.getSnapshot();
    if (includeStats && this.movingFrameTimesMs.length >= 5) {
      const sorted = [...this.movingFrameTimesMs].sort((a, b) => a - b);
      const idx = Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95));
      const p95Val = sorted[idx] ?? 0;
      this.cachedP95FrameMs = Number(p95Val.toFixed(2));
      this.cachedFpsP95 = Number((1000 / Math.max(p95Val, 0.1)).toFixed(1));
    }

    const existing = window.__TRIPWISE_GLOBE_METRICS__;
    if (!includeStats && existing) {
      existing.webglActive = !this.isContextLost && !this.disposed;
      existing.isLoopActive = this.rafId !== null || snap.isMoving;
      existing.activeSpace = this.activeSpace;
      existing.phaseLabel = snap.phaseLabel;
      existing.glideCount = this.glideCount;
      existing.totalFramesRendered = this.totalFramesRendered;
      existing.seamPeakFrameMs = this.seamPeakFrameMs;
      existing.progress = Number(snap.progress.toFixed(4));
      existing.velocity = Number(snap.velocity.toFixed(4));
      existing.target = snap.target;
      existing.drawCalls = this.renderer.info.render.calls;
      return;
    }

    window.__TRIPWISE_GLOBE_METRICS__ = {
      webglActive: !this.isContextLost && !this.disposed,
      isLoopActive: this.rafId !== null || snap.isMoving,
      activeSpace: this.activeSpace,
      phaseLabel: snap.phaseLabel,
      glideCount: this.glideCount,
      totalFramesRendered: this.totalFramesRendered,
      idleFramesAfterSettle: this.idleFramesAfterSettle,
      movingFrameTimesMs: [...this.movingFrameTimesMs],
      firstGlideFrameTimesMs: [...this.firstGlideFrameTimesMs],
      warmGlideFrameTimesMs: [...this.warmGlideFrameTimesMs],
      seamPeakFrameMs: this.seamPeakFrameMs,
      p95FrameMs: this.cachedP95FrameMs,
      fpsP95: this.cachedFpsP95,
      progress: Number(snap.progress.toFixed(4)),
      velocity: Number(snap.velocity.toFixed(4)),
      target: snap.target,
      dpr: this.dpr,
      shadowsEnabled: this.shadowsEnabled,
      drawCalls: this.renderer.info.render.calls,
    };
  }

  public dispose(): void {
    this.disposed = true;
    this.stopLoop();
    this.listeners.clear();
    this.resizeObserver.disconnect();
    this.intersectionObserver.disconnect();
    document.removeEventListener("visibilitychange", this.handleVisibilityChange);
    this.renderer.domElement.removeEventListener("webglcontextlost", this.handleContextLost);
    this.renderer.domElement.removeEventListener("webglcontextrestored", this.handleContextRestored);

    const disposeScene = (s: THREE.Scene) => {
      s.traverse((obj) => {
        if (
          obj instanceof THREE.Mesh ||
          obj instanceof THREE.LineSegments ||
          obj instanceof THREE.Line ||
          obj instanceof THREE.InstancedMesh
        ) {
          obj.geometry.dispose();
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const mat of mats) {
            for (const val of Object.values(mat)) {
              if (val && typeof val === "object" && "isTexture" in val && val.isTexture) {
                (val as THREE.Texture).dispose();
              }
            }
            mat.dispose();
          }
        }
      });
    };

    disposeScene(this.globeScene);
    this.oceanTexture?.dispose();
    this.bumpTexture?.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    if (this.renderer.domElement.parentElement === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
    delete window.__TRIPWISE_GLOBE_API__;
  }
}
