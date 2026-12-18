import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import {
  LANDING_SCENE_COLORS,
  type LandingTuningConfig,
} from "@/themes/landing-japan-presets";
import { smoothstep } from "@/lib/motion/globe-glide-controller";

/**
 * Approved Blender Architectural-Model Lake Kawaguchiko Arrival (Laptop 1440x900).
 *
 * Loads the exported Blender glTF binary (/globe/kawaguchiko-arrival.glb):
 *   - Sculpted Mount Fuji with broad Kawaguchiko base, subtle Kengamine summit asymmetry,
 *     physical radial gullies, and baked chalk-white snow channels
 *   - Restrained distant pine-sage shoreline band & hairline revetment
 *   - Finely joined Japanese hinoki timber eave (*kigumi* joinery) & tightly cropped
 *     dressed *mikage* granite waterfront corner + slatted bench edge
 *   - Upper-right flowering *Somei-Yoshino* cherry branch with pedicels, buds & blossoms
 *
 * Paired with a live Cycles-matched broken-reflection Lake Kawaguchiko water shader
 * (planar mirror reflection render target + alternating calm/rippled wind bands) and
 * the exact desktop Blender camera pose (44 mm / 37.917 deg vertical FOV on 1.191 aspect).
 */

const BLENDER_SETTLED_POS = new THREE.Vector3(0.05, 1.54, 7.85);
const BLENDER_SETTLED_LOOK = new THREE.Vector3(0.5824, 2.2031, -22.1379);
const BLENDER_SETTLED_FOV = 37.917;

/** Clear spring morning sky dome matching Blender's multiple-scattering sky gradient. */
function buildMorningSkyDome(skyColor: string): {
  mesh: THREE.Mesh;
  uniforms: {
    uZenith: { value: THREE.Color };
    uHorizon: { value: THREE.Color };
  };
} {
  const uniforms = {
    uZenith: {
      value: new THREE.Color(skyColor).lerp(new THREE.Color(LANDING_SCENE_COLORS.skyZenith), 0.45),
    },
    uHorizon: { value: new THREE.Color(LANDING_SCENE_COLORS.skyHorizon) },
  };
  const mat = new THREE.ShaderMaterial({
    uniforms,
    side: THREE.BackSide,
    depthWrite: false,
    vertexShader: `
      varying vec3 vWorldDir;
      void main() {
        vWorldDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uZenith;
      uniform vec3 uHorizon;
      varying vec3 vWorldDir;
      void main() {
        float h = clamp(vWorldDir.y * 2.35, 0.0, 1.0);
        float blend = smoothstep(0.0, 0.68, h);
        vec3 col = mix(uHorizon, uZenith, blend);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(190, 32, 20), mat);
  return { mesh, uniforms };
}

/**
 * Lake Kawaguchiko planar broken-reflection water shader.
 * Samples an inverted mirror reflection target with horizontally stretched wind-slick vs
 * rippled bands and physical grazing Fresnel so Mount Fuji's snow cap and spring sky
 * reflect cleanly across the foreground water just like the Cycles beauty render.
 */
function buildBrokenReflectionLake(
  reflectionTexture: THREE.Texture,
  skyColor: string
): {
  mesh: THREE.Mesh;
  uniforms: {
    uReflectionMap: { value: THREE.Texture };
    uDeepWater: { value: THREE.Color };
    uSkyReflect: { value: THREE.Color };
  };
} {
  const uniforms = {
    uReflectionMap: { value: reflectionTexture },
    uDeepWater: {
      value: new THREE.Color(LANDING_SCENE_COLORS.lakeDeep).lerp(
        new THREE.Color(LANDING_SCENE_COLORS.lakeShoreShadow),
        0.35
      ),
    },
    uSkyReflect: {
      value: new THREE.Color(skyColor).lerp(new THREE.Color(LANDING_SCENE_COLORS.lakeSkyReflect), 0.3),
    },
  };

  const mat = new THREE.ShaderMaterial({
    uniforms,
    vertexShader: `
      varying vec3 vWorldPos;
      varying vec4 vClipPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        vClipPos = projectionMatrix * viewMatrix * wp;
        gl_Position = vClipPos;
      }
    `,
    fragmentShader: `
      uniform sampler2D uReflectionMap;
      uniform vec3 uDeepWater;
      uniform vec3 uSkyReflect;
      varying vec3 vWorldPos;
      varying vec4 vClipPos;

      float hash21(vec2 p) {
        p = fract(p * vec2(123.34, 456.21));
        p += dot(p, p + 45.32);
        return fract(p.x * p.y);
      }

      float vnoise(vec2 p) {
        vec2 i = floor(p);
        vec2 f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        float a = hash21(i);
        float b = hash21(i + vec2(1.0, 0.0));
        float c = hash21(i + vec2(0.0, 1.0));
        float d = hash21(i + vec2(1.0, 1.0));
        return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
      }

      void main() {
        vec2 ndc = (vClipPos.xy / max(vClipPos.w, 0.0001)) * 0.5 + 0.5;
        vec2 reflUv = vec2(ndc.x, 1.0 - ndc.y);

        // Alternating horizontal calm mirror lanes & gentle wind-rippled bands (Cycles-matched!)
        float band = vnoise(vec2(vWorldPos.x * 0.14, vWorldPos.z * 0.55));
        float windMask = smoothstep(0.32, 0.68, band);

        // Fine horizontally stretched wind ripples breaking Fuji's reflection naturally
        float r1 = vnoise(vec2(vWorldPos.x * 1.15, vWorldPos.z * 8.5)) - 0.5;
        float r2 = vnoise(vec2(vWorldPos.x * 2.6, vWorldPos.z * 22.0)) - 0.5;
        float ripple = r1 * 0.72 + r2 * 0.28;

        float ampX = mix(0.004, 0.018, windMask);
        float ampY = mix(0.003, 0.014, windMask);
        vec2 uvA = clamp(reflUv + vec2(ripple * ampX, ripple * ampY), vec2(0.002), vec2(0.998));
        vec2 uvB = clamp(reflUv + vec2(-ripple * ampX * 0.7, ripple * ampY * 1.3), vec2(0.002), vec2(0.998));

        vec3 reflCol = mix(
          texture2D(uReflectionMap, uvA).rgb,
          texture2D(uReflectionMap, uvB).rgb,
          0.35 * windMask
        );

        vec3 viewDir = normalize(cameraPosition - vWorldPos);
        float fresnel = clamp(0.18 + 0.74 * pow(1.0 - max(viewDir.y, 0.0), 3.1), 0.18, 0.88);
        // Slightly calmer absorption near foreground camera, stronger sky/Fuji reflection across mid-lake
        vec3 baseWater = mix(uDeepWater, uSkyReflect, 0.18 + 0.16 * windMask);
        vec3 col = mix(baseWater, reflCol, fresnel);

        // Subtle cool depth falloff along the distant shore edge
        float shoreLine = exp(-pow((vWorldPos.z + 26.2) / 1.8, 2.0)) * 0.16;
        col = mix(col, uDeepWater * 0.85, shoreLine);

        gl_FragColor = vec4(col, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
  });

  const geo = new THREE.PlaneGeometry(116, 56, 2, 2);
  geo.rotateX(-Math.PI / 2);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.set(2.0, 0.0, -14.0);
  return { mesh, uniforms };
}

export class FujiLakeshoreSubScene {
  public readonly scene: THREE.Scene;
  private keyLight: THREE.DirectionalLight;
  private hemiLight: THREE.HemisphereLight;
  private fillLight: THREE.DirectionalLight;
  private skyUniforms: { uZenith: { value: THREE.Color }; uHorizon: { value: THREE.Color } };
  private lakeMesh: THREE.Mesh;
  private lakeUniforms: {
    uReflectionMap: { value: THREE.Texture };
    uDeepWater: { value: THREE.Color };
    uSkyReflect: { value: THREE.Color };
  };
  private reflectionRT: THREE.WebGLRenderTarget;
  private reflectionCam: THREE.PerspectiveCamera;
  private gltfGroup: THREE.Group | null = null;
  private reflectionDirty = true;
  private isLoaded = false;

  // Pre-allocated scratch vectors for 0-GC arrival camera updates
  private readonly _startPos = new THREE.Vector3();
  private readonly _startLook = new THREE.Vector3();
  private readonly _look = new THREE.Vector3();

  constructor(config: LandingTuningConfig) {
    this.scene = new THREE.Scene();

    // 1. Morning sky dome
    const sky = buildMorningSkyDome(config.skyColor);
    this.skyUniforms = sky.uniforms;
    this.scene.add(sky.mesh);

    // 2. Warm spring-morning lighting matched to Blender Cycles (sun_elevation 16.5 deg, azimuth 108 deg)
    this.hemiLight = new THREE.HemisphereLight(
      new THREE.Color(config.skyColor),
      new THREE.Color(config.sandColor),
      1.35
    );
    this.scene.add(this.hemiLight);

    const sunColor = this.computeSunColor(config.lightWarmth);
    this.keyLight = new THREE.DirectionalLight(sunColor, 2.35);
    // Warm morning sun from camera-right/slightly forward-right raking across timber joinery & Fuji's eastern slope
    this.keyLight.position.set(22.0, 8.8, 7.2);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(1024, 1024);
    this.keyLight.shadow.camera.near = 2.0;
    this.keyLight.shadow.camera.far = 48.0;
    this.keyLight.shadow.camera.left = -9.0;
    this.keyLight.shadow.camera.right = 9.0;
    this.keyLight.shadow.camera.top = 8.0;
    this.keyLight.shadow.camera.bottom = -6.0;
    this.keyLight.shadow.bias = -0.0005;
    this.keyLight.shadow.normalBias = 0.02;
    this.keyLight.shadow.radius = 2.2;
    this.scene.add(this.keyLight);

    this.fillLight = new THREE.DirectionalLight(
      new THREE.Color(LANDING_SCENE_COLORS.warmFillLight),
      0.52
    );
    this.fillLight.position.set(-14.0, 4.5, 9.0);
    this.scene.add(this.fillLight);

    // 3. Planar reflection target + broken-reflection Lake Kawaguchiko surface
    this.reflectionRT = new THREE.WebGLRenderTarget(512, 384, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      depthBuffer: true,
    });
    this.reflectionCam = new THREE.PerspectiveCamera(BLENDER_SETTLED_FOV, 1672 / 1404, 0.1, 260);

    const lake = buildBrokenReflectionLake(this.reflectionRT.texture, config.skyColor);
    this.lakeMesh = lake.mesh;
    this.lakeUniforms = lake.uniforms;
    this.scene.add(this.lakeMesh);
  }

  public async loadModel(): Promise<void> {
    if (this.isLoaded) return;
    const loader = new GLTFLoader();
    const gltf = await loader.loadAsync("/globe/kawaguchiko-arrival.glb");
    const root = gltf.scene;

    root.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        const name = obj.name;
        const isEaveOrDeck =
          name.includes("Granite") ||
          name.includes("Timber") ||
          name.includes("Hinoki") ||
          name.includes("Keta") ||
          name.includes("Taruki") ||
          name.includes("Bench") ||
          name.includes("Zinc");
        obj.castShadow = isEaveOrDeck;
        obj.receiveShadow = isEaveOrDeck;
      }
    });

    this.gltfGroup = root;
    this.scene.add(root);
    this.isLoaded = true;
    this.reflectionDirty = true;
  }

  private computeSunColor(warmth: number): THREE.Color {
    const cool = new THREE.Color(LANDING_SCENE_COLORS.coolDaylight);
    const warm = new THREE.Color(LANDING_SCENE_COLORS.warmMorningLight);
    return cool.lerp(warm, Math.max(0, Math.min(1, warmth)));
  }

  /**
   * Renders the inverted mirror reflection of Mount Fuji, spring sky, and timber eave
   * into the 512x384 reflection render target before the main lakeshore draw.
   */
  public updateReflection(renderer: THREE.WebGLRenderer, mainCam: THREE.PerspectiveCamera, force = false): void {
    if (!force && !this.reflectionDirty) return;
    this.reflectionDirty = false;

    this.reflectionCam.aspect = mainCam.aspect;
    this.reflectionCam.fov = mainCam.fov;
    this.reflectionCam.near = mainCam.near;
    this.reflectionCam.far = mainCam.far;
    this.reflectionCam.position.set(mainCam.position.x, -mainCam.position.y, mainCam.position.z);

    // Mirror look target across water plane y = 0
    this.reflectionCam.up.set(0, 1, 0);
    this.reflectionCam.lookAt(this._look.x, -this._look.y, this._look.z);
    this.reflectionCam.updateProjectionMatrix();

    const prevTarget = renderer.getRenderTarget();
    const prevAutoUpdate = renderer.shadowMap.autoUpdate;
    const prevNeedsUpdate = renderer.shadowMap.needsUpdate;
    renderer.shadowMap.autoUpdate = false;
    renderer.shadowMap.needsUpdate = false;

    this.lakeMesh.visible = false;
    renderer.setRenderTarget(this.reflectionRT);
    renderer.clear();
    renderer.render(this.scene, this.reflectionCam);
    renderer.setRenderTarget(prevTarget);
    this.lakeMesh.visible = true;

    renderer.shadowMap.autoUpdate = prevAutoUpdate;
    renderer.shadowMap.needsUpdate = prevNeedsUpdate;
  }

  /**
   * Evaluates the shallow lateral reveal camera into the EXACT approved desktop Blender pose.
   * Laptop-only fixed camera (44 mm / 37.917 deg vertical FOV on 1.191 stage aspect).
   */
  public applyArrivalCamera(camera: THREE.PerspectiveCamera, localT: number): void {
    const t = Math.max(0, Math.min(1, localT));
    const reveal = smoothstep(0.0, 1.0, t);

    // Shallow lateral approach along the shoreline diagonal into the exact Blender Camera_Desktop pose
    this._startPos.set(-1.35, 2.02, 9.15);
    this._startLook.set(-0.35, 1.92, -22.1379);

    const lateralArc = Math.sin(reveal * Math.PI) * 0.22;
    camera.position.lerpVectors(this._startPos, BLENDER_SETTLED_POS, reveal);
    camera.position.x -= lateralArc * 0.45;
    camera.position.y += Math.sin(reveal * Math.PI) * 0.06;

    this._look.lerpVectors(this._startLook, BLENDER_SETTLED_LOOK, reveal);
    camera.up.set(0, 1, 0);
    camera.lookAt(this._look);

    const targetFov = THREE.MathUtils.lerp(35.5, BLENDER_SETTLED_FOV, reveal);
    if (Math.abs(camera.fov - targetFov) > 0.01) {
      camera.fov = targetFov;
      camera.updateProjectionMatrix();
    }
    this.reflectionDirty = true;
  }

  public applyTuning(config: LandingTuningConfig): void {
    const sunColor = this.computeSunColor(config.lightWarmth);
    this.keyLight.color.copy(sunColor);
    this.hemiLight.color.set(config.skyColor);
    this.hemiLight.groundColor.set(config.sandColor);
    this.skyUniforms.uZenith.value
      .set(config.skyColor)
      .lerp(new THREE.Color(LANDING_SCENE_COLORS.skyZenith), 0.45);
    this.skyUniforms.uHorizon.value.set(config.pageColor);
    this.lakeUniforms.uSkyReflect.value
      .set(config.skyColor)
      .lerp(new THREE.Color(LANDING_SCENE_COLORS.lakeSkyReflect), 0.3);
    this.reflectionDirty = true;
  }

  public setShadowsEnabled(enabled: boolean): void {
    this.keyLight.castShadow = enabled;
  }

  public dispose(): void {
    this.reflectionRT.dispose();
    this.scene.traverse((obj) => {
      if (obj instanceof THREE.Mesh || obj instanceof THREE.InstancedMesh) {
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
    this.gltfGroup = null;
  }
}
