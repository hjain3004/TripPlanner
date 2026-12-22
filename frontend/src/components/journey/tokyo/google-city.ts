import type { Camera, Object3D, WebGLRenderer } from "three";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { TilesRenderer } from "3d-tiles-renderer/three";
import { GLTFExtensionsPlugin, GoogleCloudAuthPlugin, ReorientationPlugin, TilesFadePlugin } from "3d-tiles-renderer/plugins";
import { CENTRE } from "./tokyo-path";

/** Smaller is sharper and downloads more. Google suggests 20. */
const SHARPNESS = 14;
const RAD = Math.PI / 180;

export type GoogleCity = {
  group: Object3D;
  ready: () => boolean;
  resize: (camera: Camera, renderer: WebGLRenderer) => void;
  update: (camera: Camera) => void;
  /** Google asks for the owners of the pictures on screen to be named. */
  credits: () => string;
  dispose: () => void;
};

/** Google's photographed 3D city, streamed as the camera moves. Nothing is stored. One counted use per call. */
export function googleCity(apiToken: string, onFail: (reason: string) => void): GoogleCity {
  const tiles = new TilesRenderer();
  const draco = new DRACOLoader().setDecoderPath("/journey/draco/");
  tiles.registerPlugin(new GoogleCloudAuthPlugin({ apiToken })); // no automatic renewal: each one would count as another use
  tiles.registerPlugin(new GLTFExtensionsPlugin({ dracoLoader: draco }));
  tiles.registerPlugin(new ReorientationPlugin({ lat: CENTRE.lat * RAD, lon: CENTRE.lon * RAD, height: CENTRE.height }));
  tiles.registerPlugin(new TilesFadePlugin());
  tiles.errorTarget = SHARPNESS;
  let drawn = false, gone = false, wrote = 0, text = "";
  tiles.addEventListener("load-model", () => { drawn = true; });
  tiles.addEventListener("load-error", () => {
    // Without a first model there is no city at all. A single missing piece later is not a failure.
    if (!drawn && !gone) onFail("Google's 3D city did not load");
  });
  return {
    group: tiles.group,
    ready: () => drawn && tiles.visibleTiles.size > 0 && tiles.loadProgress > 0.92,
    resize: (camera, renderer) => {
      tiles.setCamera(camera);
      tiles.setResolutionFromRenderer(camera, renderer);
    },
    update: (camera) => {
      if (gone) return;
      camera.updateMatrixWorld();
      tiles.update();
    },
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
