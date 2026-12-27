/**
 * The tea-room camera, written down so the "Open the bill" button can be placed before the model has arrived.
 * Pure maths, no Three.js. Values come from the Blender calibration: 0.789 m eye height, 3° pitch.
 */
export const ROOM_CAMERA = { y: 0.789, pitchDeg: 3, fovYDeg: 43.6028 } as const;
/** Matches shot-shader.ts (`asp = 2560./1440.`). Vertical FOV stays fixed for aspect <= 16/9. */
export const FILM_ASPECT = 2560 / 1440;
/** On the tatami just past the tray's right-hand end, where the words start (Three.js axes, metres). */
export const CUE_WORLD = { x: 0.652, y: 0, z: -2.262 } as const;

type Point3 = { x: number; y: number; z: number };

/** Where a point in the room lands in a stage of the given CSS size, using the film's crop rule. */
export function projectRoomPoint(world: Point3, width: number, height: number): { x: number; y: number } {
  const pitch = (ROOM_CAMERA.pitchDeg * Math.PI) / 180;
  const relY = world.y - ROOM_CAMERA.y;
  // Camera pitched down by `pitch`: forward (0, -sin, -cos), up (0, cos, -sin), right (1, 0, 0).
  const depth = relY * -Math.sin(pitch) + world.z * -Math.cos(pitch);
  const up = relY * Math.cos(pitch) + world.z * -Math.sin(pitch);
  const aspect = width / height;
  let tanHalf = Math.tan((ROOM_CAMERA.fovYDeg * Math.PI) / 360);
  if (aspect > FILM_ASPECT) tanHalf *= FILM_ASPECT / aspect;
  const ndcX = world.x / depth / (tanHalf * aspect);
  const ndcY = up / depth / tanHalf;
  return { x: (ndcX * 0.5 + 0.5) * width, y: (-ndcY * 0.5 + 0.5) * height };
}
