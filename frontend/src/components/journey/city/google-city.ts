import { MathUtils, Mesh, MeshBasicMaterial, type Camera, type Object3D, type Vector2 } from "three";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { TilesRenderer } from "3d-tiles-renderer/three";
import { GoogleCloudAuthPlugin } from "3d-tiles-renderer/core/plugins";
import { GLTFExtensionsPlugin, ReorientationPlugin, TilesFadePlugin } from "3d-tiles-renderer/plugins";
import type { City } from "./cities";

/** Allowed error on screen, in points. Smaller is sharper and downloads more. On the move nobody sees the last bit of detail. */
const MOVING = 11;
const RESTING = 6;
/** Far streets lie in the haze and need less: this many pixels more error is allowed from about four kilometres on. */
const FAR_SLACK = 34;
const FAR_FROM = 1 / 3200;
/** Bytes of city kept on the graphics card. */
const [KEEP, KEEP_AT_MOST] = typeof navigator !== "undefined" && ((navigator as { deviceMemory?: number }).deviceMemory ?? 8) < 8 ? [0.6e9, 0.8e9] : [1.2e9, 1.7e9];

export type GoogleCity = ReturnType<typeof googleCity>;

/**
 * Google's photographed 3D city, streamed as the camera moves. Nothing is stored.
 * Each call is one counted use, good for at least three hours, so call it once per visit.
 */
export function googleCity(apiToken: string, { centre }: City, finest: number, onFail: (reason: string) => void) {
  const tiles = new TilesRenderer();
  const draco = new DRACOLoader().setDecoderPath("/journey/draco/");
  tiles.registerPlugin(new GoogleCloudAuthPlugin({ apiToken })); // no automatic renewal: each one would count as another use
  tiles.registerPlugin(new GLTFExtensionsPlugin({ dracoLoader: draco }));
  tiles.registerPlugin(new ReorientationPlugin({ lat: MathUtils.degToRad(centre.lat), lon: MathUtils.degToRad(centre.lon), height: centre.height }));
  tiles.registerPlugin(new TilesFadePlugin());
  tiles.errorTarget = 2 * MOVING;
  tiles.errorFalloff = FAR_SLACK;
  tiles.errorFalloffDensity = FAR_FROM;
  tiles.parseQueue.maxJobs = 8;
  tiles.lruCache.minBytesSize = KEEP;
  tiles.lruCache.maxBytesSize = KEEP_AT_MOST;
  let drawn = false, gone = false, wrote = 0, text = "";
  tiles.addEventListener("load-model", ({ scene }: { scene: Object3D }) => {
    drawn = true;
    // Roofs and streets are seen at a flat angle, where plain sampling smears them.
    scene.traverse((item) => {
      if (item instanceof Mesh && item.material instanceof MeshBasicMaterial && item.material.map) item.material.map.anisotropy = finest;
    });
  });
  tiles.addEventListener("load-error", () => {
    // Without a first model there is no city at all. A single missing piece later is not a failure.
    if (!drawn && !gone) onFail("Google's 3D city did not load");
  });
  return {
    group: tiles.group as Object3D,
    /** How much of what the cameras see is there, 0 to 1. */
    loaded: () => (drawn && tiles.visibleTiles.size > 0 ? tiles.loadProgress : 0),
    /** Pieces still on their way. */
    pending: () => {
      const { queued, downloading, parsing } = (tiles as unknown as { stats: Record<"queued" | "downloading" | "parsing", number> }).stats; // missing from the library's types
      return queued + downloading + parsing;
    },
    /** `ratio` is the number of pixels in a point. */
    detail: (still: boolean, ratio: number) => { tiles.errorTarget = (still ? RESTING : MOVING) * ratio; },
    /** `share` below 1 asks for less detail. */
    watch: (camera: Camera, size: Vector2, share = 1) => {
      tiles.setCamera(camera);
      tiles.setResolution(camera, size.x * share, size.y * share);
    },
    unwatch: (camera: Camera) => { tiles.deleteCamera(camera); },
    update: () => { if (!gone) tiles.update(); },
    /** Google asks for the owners of the pictures on screen to be named. */
    credits: () => {
      if (performance.now() - wrote < 500) return text;
      wrote = performance.now();
      text = tiles.getAttributions().filter((item) => item.type === "string").map((item) => String(item.value)).join("; ");
      return text;
    },
    dispose: () => {
      if (gone) return;
      gone = true;
      tiles.group.removeFromParent();
      tiles.dispose();
      draco.dispose();
    },
  };
}
