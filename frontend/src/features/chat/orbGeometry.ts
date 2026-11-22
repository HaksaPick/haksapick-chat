/**
 * Tiny deterministic 3D orbit projection for HaksaPick's decorative AI orb.
 * Coordinates are normalized around the origin; the renderer draws them with
 * Canvas 2D, so no WebGL dependency or user/network data is required.
 */
export type OrbSize = 'launcher' | 'hero' | 'thinking';

export type OrbPoint = {
  x: number;
  y: number;
  z: number;
  radius: number;
  tint: number;
  orbit: number;
};

const TAU = Math.PI * 2;
const ORBITS = [
  { radius: 0.347, tilt: 0.78, yaw: 0.31, roll: -0.28, speed: 1, tint: 0 },
  { radius: 0.39, tilt: -0.43, yaw: 0.89, roll: 0.69, speed: -0.83, tint: 1 },
  { radius: 0.265, tilt: 1.19, yaw: -0.57, roll: 0.38, speed: 0.61, tint: 2 },
] as const;

/** One small pearl on a tilted 3D orbit. phase is continuous across mode changes. */
export function orbitPoint(orbit: number, fraction: number, phase: number): OrbPoint {
  const band = ORBITS[orbit];
  if (!band) throw new RangeError('unknown_orbit');
  const angle = TAU * fraction + phase * band.speed + orbit * 0.48;
  const radius = band.radius + Math.sin(fraction * TAU * 5 + orbit) * 0.009;

  const x0 = radius * Math.cos(angle);
  const y0 = radius * Math.sin(angle);
  const y1 = y0 * Math.cos(band.tilt);
  const z1 = y0 * Math.sin(band.tilt);
  const x2 = x0 * Math.cos(band.yaw) + z1 * Math.sin(band.yaw);
  const z2 = -x0 * Math.sin(band.yaw) + z1 * Math.cos(band.yaw);
  const roll = band.roll + phase * (0.028 + orbit * 0.014);
  return {
    x: x2 * Math.cos(roll) - y1 * Math.sin(roll),
    y: x2 * Math.sin(roll) + y1 * Math.cos(roll),
    z: z2,
    radius: 0.0095,
    tint: band.tint,
    orbit,
  };
}

/** Rounded dust in the globe: a separate slower rotation adds inner depth. */
function innerPoint(index: number, count: number, phase: number): OrbPoint {
  const fraction = (index + 0.5) / count;
  const y = 1 - 2 * fraction;
  const around = index * 2.399963 + phase * 0.47;
  const radial = Math.sqrt(Math.max(0, 1 - y * y));
  const shell = 0.18 + 0.05 * Math.sin(index * 1.8);
  return {
    x: Math.cos(around) * radial * shell,
    y: y * shell,
    z: Math.sin(around) * radial * shell,
    radius: 0.0058,
    tint: 2,
    orbit: 3,
  };
}

/** Stable point count: smaller button needs fewer dots than the hero. */
export function orbParticles(phase: number, size: OrbSize): OrbPoint[] {
  const counts = size === 'launcher' ? [12, 11, 9] : [28, 25, 22];
  const innerCount = size === 'launcher' ? 6 : 18;
  const particles: OrbPoint[] = [];

  counts.forEach((count, orbit) => {
    for (let i = 0; i < count; i++) {
      const point = orbitPoint(orbit, i / count, phase);
      particles.push({
        ...point,
        radius: point.radius * (0.83 + (i % 5) * 0.11),
      });
    }
  });
  for (let i = 0; i < innerCount; i++) {
    particles.push(innerPoint(i, innerCount, phase));
  }
  return particles;
}

/** Perspective is intentionally subtle: cute beads, not a sharp wireframe. */
export function projectOrbPoint(point: OrbPoint, diameter: number): {
  x: number; y: number; radius: number; alpha: number;
} {
  const perspective = 1 + point.z * 0.68;
  return {
    x: diameter * (0.5 + point.x * perspective),
    y: diameter * (0.5 + point.y * perspective),
    radius: Math.max(0.55, diameter * point.radius * (0.92 + point.z * 0.7)),
    alpha: Math.max(0.28, Math.min(1, 0.68 + point.z * 1.3)),
  };
}
