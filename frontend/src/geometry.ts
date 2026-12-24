import type { Opening, Vec2, Wall } from './types'

/** Box in wall-local coordinates: X along the wall, Y across the thickness
 *  (inward from the exterior face line), Z up. */
export interface WallBox {
  x: number
  y: number
  z: number
  w: number
  d: number
  h: number
}

/** Rotation about Z that maps local +X onto the wall's start->end direction. */
export function wallAngle(start: Vec2, end: Vec2): number {
  return Math.atan2(end.y - start.y, end.x - start.x)
}

function span(o: Opening) {
  const z0 = o.kind === 'door' ? 0 : o.sill_height
  const z1 = o.kind === 'door' ? o.clear_height : o.sill_height + o.clear_height
  return { a: o.position - o.clear_width / 2, b: o.position + o.clear_width / 2, z0, z1 }
}

/** Solid wall pieces with a rectangular hole cut for each opening.
 *
 * The wall's start->end line is the exterior face location line; the body
 * extends inward by the full thickness. `cut` clips everything to a plan
 * section height (default Infinity = full 3D).
 */
export function wallSolids(wall: Wall, openings: Opening[], cut = Infinity): WallBox[] {
  const len = Math.hypot(wall.end.x - wall.start.x, wall.end.y - wall.start.y)
  const spans = openings.map(span).sort((p, q) => p.a - q.a)
  const out: WallBox[] = []
  const add = (x0: number, x1: number, z0: number, z1: number) => {
    const zTop = Math.min(z1, cut)
    if (x1 - x0 <= 1e-9 || zTop - z0 <= 1e-9) return
    out.push({ x: (x0 + x1) / 2, y: wall.thickness / 2, z: (z0 + zTop) / 2, w: x1 - x0, d: wall.thickness, h: zTop - z0 })
  }
  let cursor = 0
  for (const s of spans) {
    const a = Math.max(0, s.a)
    const b = Math.min(len, s.b)
    if (b <= cursor) continue
    add(cursor, a, 0, wall.height)
    if (s.z0 > 0) add(a, b, 0, s.z0)
    if (s.z1 < wall.height) add(a, b, s.z1, wall.height)
    cursor = Math.max(cursor, b)
  }
  add(cursor, len, 0, wall.height)
  return out
}

/** Door panel or window glass filling the opening hole (null if cut clips it). */
export function openingInfill(wall: Wall, opening: Opening, cut = Infinity): WallBox | null {
  const t = wall.thickness
  const { a, b, z0, z1 } = span(opening)
  const zTop = Math.min(z1, cut)
  if (zTop - z0 <= 1e-9) return null
  if (opening.kind === 'door') {
    return { x: (a + b) / 2, y: t / 2, z: zTop / 2, w: b - a, d: t * 0.6, h: zTop }
  }
  const inset = 0.02
  return {
    x: (a + b) / 2,
    y: t / 2,
    z: (z0 + zTop) / 2,
    w: b - a - inset * 2,
    d: t - inset * 2,
    h: zTop - z0 - inset * 2,
  }
}
