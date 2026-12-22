import * as THREE from "three";

/** Plain blocks in the rough shape of Shinjuku, for working on the flight without Google's city. Not a real map. */
export function standInCity(colour: (name: string) => string): THREE.Group {
  const group = new THREE.Group();
  let seed = 7;
  const random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const east = (x: number) => -x;
  const flat = new THREE.MeshLambertMaterial({ color: colour("--jr-block-ground") });
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(60000, 60000).rotateX(-Math.PI / 2), flat);
  ground.receiveShadow = true;
  group.add(ground);
  const garden = new THREE.Mesh(
    new THREE.CircleGeometry(1, 48).rotateX(-Math.PI / 2),
    new THREE.MeshLambertMaterial({ color: colour("--jr-block-garden") }),
  );
  garden.scale.set(480, 1, 300);
  garden.position.set(east(950), 4, -570);
  garden.receiveShadow = true;
  group.add(garden);

  type Block = [x: number, z: number, width: number, depth: number, height: number, tone: number];
  const blocks: Block[] = [];
  // The towers west of the station.
  const towers: [number, number, number, number, number][] = [
    [-650, -78, 95, 50, 243], [-650, -190, 90, 60, 163], [-235, 155, 48, 48, 204], [-420, 60, 60, 45, 223], [-520, 190, 55, 50, 210],
    [-400, 190, 58, 44, 200], [-560, 60, 50, 50, 180], [-420, -80, 60, 44, 178], [-540, -90, 48, 52, 170], [-800, 60, 70, 50, 200],
    [-900, -480, 80, 80, 235], [-1100, -560, 60, 60, 234], [260, 540, 48, 40, 225], [150, 480, 40, 40, 130], [80, -560, 70, 45, 185],
  ];
  towers.forEach(([x, z, w, d, h]) => blocks.push([x, z, w, d, h, 0.92]));
  for (let x = -4200; x < 4200; x += 46)
    for (let z = -3600; z < 3600; z += 40) {
      const px = x + (random() - 0.5) * 10, pz = z + (random() - 0.5) * 8;
      if (random() < 0.1 || Math.abs(px + (pz * 0.1)) < 42) continue; // small gaps, and the railway
      if (((px - 950) / 505) ** 2 + ((pz + 570) / 325) ** 2 < 1) continue; // the garden
      if (Math.round(x / 46) % 6 === 0 || Math.round(z / 40) % 7 === 0) continue; // wide streets
      if (towers.some(([tx, tz, w, d]) => Math.abs(px - tx) < w / 2 + 34 && Math.abs(pz - tz) < d / 2 + 32)) continue;
      const near = Math.exp(-((px / 900) ** 2) - (pz / 800) ** 2);
      blocks.push([px, pz, 20 + random() * 18, 18 + random() * 15, 9 + random() * 16 + near * random() * 55, 0.78 + random() * 0.22]);
    }
  const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0), new THREE.MeshLambertMaterial(), blocks.length);
  const place = new THREE.Matrix4(), tint = new THREE.Color();
  blocks.forEach(([x, z, w, d, h, tone], i) => {
    mesh.setMatrixAt(i, place.makeScale(w, h, d).setPosition(east(x), 0, z));
    mesh.setColorAt(i, tint.set(colour("--jr-block")).multiplyScalar(tone));
  });
  mesh.castShadow = mesh.receiveShadow = true;
  group.add(mesh);

  const sun = new THREE.DirectionalLight(colour("--jr-block-sun"), 2.9);
  sun.position.set(east(2600), 1900, -1500);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  const lens = sun.shadow.camera;
  lens.left = lens.bottom = -2100;
  lens.right = lens.top = 2100;
  lens.near = 100;
  lens.far = 7000;
  sun.shadow.bias = -0.0006;
  sun.shadow.normalBias = 2;
  group.add(sun, sun.target, new THREE.HemisphereLight(colour("--jr-city-haze"), colour("--jr-block-shade"), 1.7));
  return group;
}
