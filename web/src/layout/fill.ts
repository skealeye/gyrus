/** "Fill empty slots": the area each slot shows when taken slots grow over empty ones. Display only. Pure. */
import type { Grid, Zone } from "./layouts";

const inside = (a: Zone, b: Zone) => a.c >= b.c && a.r >= b.r && a.c + a.cs <= b.c + b.cs && a.r + a.rs <= b.r + b.rs;
const overlap = (a: Zone, b: Zone) => a.c < b.c + b.cs && b.c < a.c + a.cs && a.r < b.r + b.rs && b.r < a.r + a.rs;
const sum = (t: number[], from: number, n: number) => t.slice(from, from + n).reduce((a, b) => a + b, 0);

/** The strips beside `z`, one per direction and depth (right, down, left, up), as the rectangle `z` would become. */
function grown(z: Zone, cols: number, rows: number): Zone[] {
  const out: Zone[] = [];
  for (let d = 1; z.c + z.cs + d <= cols; d++) out.push({ ...z, cs: z.cs + d });
  for (let d = 1; z.r + z.rs + d <= rows; d++) out.push({ ...z, rs: z.rs + d });
  for (let d = 1; z.c - d >= 0; d++) out.push({ ...z, c: z.c - d, cs: z.cs + d });
  for (let d = 1; z.r - d >= 0; d++) out.push({ ...z, r: z.r - d, rs: z.rs + d });
  return out;
}

type Growth = { slot: number; to: Zone; eats: number[]; gain: number };

/**
 * The area each slot shows, by slot index: a taken slot its grown area; an empty slot that nothing grew over its own
 * zone (still shown as empty); an empty slot that was grown over, null. A taken slot grows into a strip beside it
 * when the strip is exactly made of whole empty slots, so the result is always a rectangle. Repeated until nothing
 * can grow, each time taking the growth that gains the most area (in track fractions), ties by slot order, then
 * right, down, left, up. No two shown areas overlap and all stay inside the grid.
 */
export function fillZones(grid: Grid, occupied: boolean[]): (Zone | null)[] {
  const shown: (Zone | null)[] = grid.zones.map((z) => ({ ...z }));
  const area = (z: Zone) => sum(grid.cols, z.c, z.cs) * sum(grid.rows, z.r, z.rs);
  const empty = (i: number) => !occupied[i] && shown[i] !== null;
  for (;;) {
    let best = null as Growth | null; // "as": TS can't see the assignments inside the callbacks
    shown.forEach((z, slot) => {
      if (!z || !occupied[slot]) return;
      for (const to of grown(z, grid.cols.length, grid.rows.length)) {
        const eats: number[] = [];
        let ok = true;
        shown.forEach((o, j) => {
          if (!ok || !o || j === slot || !overlap(o, to)) return;
          if (empty(j) && inside(o, to)) eats.push(j);
          else ok = false; // a taken slot, or an empty one only partly inside: not a clean rectangle
        });
        if (!ok || !eats.length) continue;
        const gain = area(to) - area(z);
        if (!best || gain > best.gain + 1e-9) best = { slot, to, eats, gain };
      }
    });
    if (!best) return shown;
    const { slot, to, eats } = best;
    shown[slot] = to;
    for (const j of eats) shown[j] = null;
  }
}
