import assert from 'node:assert/strict'
import { openingInfill, wallAngle, wallSolids } from '../src/geometry.ts'
import type { Opening, Wall } from '../src/types.ts'

const near = (a: number, b: number) => Math.abs(a - b) < 1e-9
const findH = (boxes: { h: number }[], h: number) => boxes.find((b) => near(b.h, h))

const wall: Wall = {
  id: 'w-south',
  storey_id: 's1',
  start: { x: 0, y: 0 },
  end: { x: 8, y: 0 },
  thickness: 0.2,
  height: 2.4,
}

// South wall runs +X -> angle 0.
assert.equal(wallAngle(wall.start, wall.end), 0)

// No openings -> one full-length, full-height solid.
const full = wallSolids(wall, [])
assert.equal(full.length, 1)
assert.equal(full[0].w, 8)
assert.equal(full[0].h, 2.4)
assert.equal(full[0].d, 0.2)

// A 1 m-wide door at x=4 cuts a full-height hole: [0,3.5] + lintel + [4.5,8].
const door: Opening = {
  id: 'd',
  wall_id: 'w-south',
  kind: 'door',
  position: 4,
  clear_width: 1,
  clear_height: 2.1,
  sill_height: 0,
}
const solids = wallSolids(wall, [door])
assert.equal(solids.length, 3)
const segs = solids.filter((b) => near(b.h, 2.4))
assert.equal(segs.length, 2)
assert.ok(near(segs[0].w, 3.5), 'gap starts at 3.5')
const lintel = findH(solids, 0.3)!
assert.ok(near(lintel.w, 1))
assert.ok(near(lintel.z, 2.25), 'lintel spans 2.1..2.4')

// Door infill fills 0..2.1.
const d = openingInfill(wall, door)
assert.ok(near(d.w, 1))
assert.ok(near(d.h, 2.1))

// A window keeps a sill (0..0.9) and a lintel (2.1..2.4); glass fills the hole.
const win: Opening = {
  id: 'w',
  wall_id: 'w-south',
  kind: 'window',
  position: 6,
  clear_width: 1.2,
  clear_height: 1.2,
  sill_height: 0.9,
}
const ws = wallSolids(wall, [win])
assert.equal(ws.length, 4)
const sill = findH(ws, 0.9)!
const wlintel = findH(ws, 0.3)!
assert.ok(near(sill.w, 1.2))
assert.ok(near(wlintel.w, 1.2))
const glass = openingInfill(wall, win)
assert.ok(near(glass.z, 1.5), 'glass centered at (0.9+2.1)/2')
assert.ok(near(glass.h, 1.16), 'glass inset 0.02 each side')

// Plan cut at 1.2 m: lintel (2.1..2.4) is dropped, walls cap at 1.2, glass survives.
const cut = wallSolids(wall, [win], 1.2)
assert.equal(cut.length, 3, 'lintel above the cut is removed')
assert.ok(cut.every((b) => b.h <= 1.2 + 1e-9))
const cutGlass = openingInfill(wall, win, 1.2)!
assert.ok(near(cutGlass.h, 0.26), 'glass clipped to the cut')

console.log('geometry verify: OK')
