// Invented landscapes for banners: smooth height and damp fields pick a painted tile per hex,
// so mountains gather, coasts face water, and the same seed always gives the same land.
export interface SceneHex {
  q: number;
  r: number;
  image?: string;
  color?: string;
}

function hash(seed: string): number {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  return h >>> 0;
}

/** 0..1 for a lattice point. */
function dot(seed: number, x: number, y: number): number {
  let h = seed ^ Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

const ease = (t: number) => t * t * (3 - 2 * t);

function noise(seed: number, x: number, y: number): number {
  const [x0, y0] = [Math.floor(x), Math.floor(y)];
  const [u, v] = [ease(x - x0), ease(y - y0)];
  const top = dot(seed, x0, y0) * (1 - u) + dot(seed, x0 + 1, y0) * u;
  const low = dot(seed, x0, y0 + 1) * (1 - u) + dot(seed, x0 + 1, y0 + 1) * u;
  return top * (1 - v) + low * v;
}

function terrain(height: number, damp: number, odd: number): string {
  if (height < 0.2) return "ocean";
  if (height < 0.27) return "lake";
  if (height > 0.8) return "mountains-snow";
  if (height > 0.7) return "mountains";
  if (height > 0.62) return odd > 0.5 ? "hills-rocky" : "hills";
  if (damp > 0.72) return height < 0.4 ? "swamp" : "forest-ancient";
  if (damp > 0.55) return odd > 0.5 ? "forest-dense" : "forest";
  if (damp < 0.25) return "scrub";
  if (odd > 0.93) return "village";
  return odd > 0.7 ? "farmland" : "plains";
}

/** Hexes covering an 840x340 banner. With a `frontier` it covers a 1200x600 backdrop instead,
 *  explored in the middle with a ragged edge where the bare outlines begin. */
export function inventScene(seed: string, frontier = false): { q: number; r: number; tile: string | null }[] {
  const s = hash(seed);
  const [across, down] = frontier ? [11, 7] : [8, 4];
  const out: { q: number; r: number; tile: string | null }[] = [];
  for (let r = -down; r <= down; r++)
    for (let col = -across; col <= across; col++) {
      const q = col - Math.floor(r / 2);
      const [x, y] = [q + r / 2, r];
      const height = noise(s, x / 4.5 + 100, y / 3.5 + 100);
      const damp = noise(s + 7, x / 4 + 200, y / 3 + 200);
      const ragged = noise(s + 13, x / 1.5 + 300, y / 1.5 + 300) * 4;
      const known = !frontier || Math.hypot(x, y * 1.3) - ragged < 4.5;
      out.push({ q, r, tile: known ? terrain(height, damp, dot(s + 3, q, r)) : null });
    }
  return out;
}
