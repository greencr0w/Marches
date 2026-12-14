// Axial hex geometry. Matches backend app/modules/maps/hexgrid.py.
export type Orientation = "pointy" | "flat";
export interface Axial {
  q: number;
  r: number;
}

export const DIRECTIONS: Axial[] = [
  { q: 1, r: 0 },
  { q: 1, r: -1 },
  { q: 0, r: -1 },
  { q: -1, r: 0 },
  { q: -1, r: 1 },
  { q: 0, r: 1 },
];

const SQRT3 = Math.sqrt(3);

export const key = (q: number, r: number) => `${q},${r}`;

export function neighbours({ q, r }: Axial): Axial[] {
  return DIRECTIONS.map((d) => ({ q: q + d.q, r: r + d.r }));
}

export function toPixel({ q, r }: Axial, size: number, o: Orientation): [number, number] {
  return o === "pointy"
    ? [size * SQRT3 * (q + r / 2), size * 1.5 * r]
    : [size * 1.5 * q, size * SQRT3 * (r + q / 2)];
}

export function corners(size: number, o: Orientation): [number, number][] {
  const start = o === "pointy" ? 30 : 0;
  return Array.from({ length: 6 }, (_, i) => {
    const a = ((start + 60 * i) * Math.PI) / 180;
    return [size * Math.cos(a), size * Math.sin(a)] as [number, number];
  });
}

export function offsetToAxial(col: number, row: number, o: Orientation): Axial {
  return o === "pointy"
    ? { q: col - (row - (row & 1)) / 2, r: row }
    : { q: col, r: row - (col - (col & 1)) / 2 };
}

export function axialToOffset({ q, r }: Axial, o: Orientation): [number, number] {
  return o === "pointy" ? [q + (r - (r & 1)) / 2, r] : [q, r + (q - (q & 1)) / 2];
}

export function inBounds(a: Axial, o: Orientation, cols: number, rows: number): boolean {
  const [c, r] = axialToOffset(a, o);
  return c >= 0 && c < cols && r >= 0 && r < rows;
}

/** Every hex in the editable area, in offset order. */
export function gridCells(cols: number, rows: number, o: Orientation): Axial[] {
  const out: Axial[] = [];
  for (let row = 0; row < rows; row++) for (let col = 0; col < cols; col++) out.push(offsetToAxial(col, row, o));
  return out;
}
