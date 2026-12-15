/**
 * A small force-directed layout (spring edges, repelling nodes, gentle pull to the centre).
 * Deterministic: starts nodes on a circle in input order, so the same wiki draws the same way.
 */
export interface Pt {
  x: number;
  y: number;
}

export function forceLayout(n: number, edges: [number, number][], opts: { width: number; height: number; iterations?: number }): Pt[] {
  const { width, height } = opts;
  const iterations = opts.iterations ?? 300;
  const cx = width / 2;
  const cy = height / 2;
  const r0 = Math.min(width, height) * 0.35;
  const pts: Pt[] = Array.from({ length: n }, (_, i) => ({
    x: cx + r0 * Math.cos((2 * Math.PI * i) / Math.max(n, 1)),
    y: cy + r0 * Math.sin((2 * Math.PI * i) / Math.max(n, 1)),
  }));
  if (n <= 1) return n ? [{ x: cx, y: cy }] : [];
  const k = Math.sqrt((width * height) / n) * 0.6; // ideal edge length
  for (let it = 0; it < iterations; it++) {
    const t = (1 - it / iterations) * k * 0.2; // cooling step limit
    const d = pts.map(() => ({ x: 0, y: 0 }));
    for (let i = 0; i < n; i++)
      for (let j = i + 1; j < n; j++) {
        let dx = pts[i].x - pts[j].x;
        let dy = pts[i].y - pts[j].y;
        let dist = Math.hypot(dx, dy);
        if (dist < 0.01) {
          dx = 0.01 * (i - j);
          dy = 0.01;
          dist = Math.hypot(dx, dy);
        }
        const f = (k * k) / dist;
        d[i].x += (dx / dist) * f;
        d[i].y += (dy / dist) * f;
        d[j].x -= (dx / dist) * f;
        d[j].y -= (dy / dist) * f;
      }
    for (const [a, b] of edges) {
      if (a === b) continue;
      const dx = pts[a].x - pts[b].x;
      const dy = pts[a].y - pts[b].y;
      const dist = Math.max(Math.hypot(dx, dy), 0.01);
      const f = (dist * dist) / k;
      d[a].x -= (dx / dist) * f;
      d[a].y -= (dy / dist) * f;
      d[b].x += (dx / dist) * f;
      d[b].y += (dy / dist) * f;
    }
    for (let i = 0; i < n; i++) {
      d[i].x += (cx - pts[i].x) * 0.05 * (k / 10);
      d[i].y += (cy - pts[i].y) * 0.05 * (k / 10);
      const len = Math.max(Math.hypot(d[i].x, d[i].y), 0.01);
      pts[i].x += (d[i].x / len) * Math.min(len, t);
      pts[i].y += (d[i].y / len) * Math.min(len, t);
      pts[i].x = Math.min(width - 20, Math.max(20, pts[i].x));
      pts[i].y = Math.min(height - 20, Math.max(20, pts[i].y));
    }
  }
  return pts;
}
