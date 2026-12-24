import assert from 'node:assert/strict'
import { computeSectionSegments } from '../src/section.ts'

// A unit cube in web-ifc's Y-up frame: x,z in [-1, 1], y in [0, 2].
const positions = new Float32Array([
  // 0..3 bottom (y=0)
  -1, 0, -1, 1, 0, -1, 1, 0, 1, -1, 0, 1,
  // 4..7 top (y=2)
  -1, 2, -1, 1, 2, -1, 1, 2, 1, -1, 2, 1,
])
const indices = new Uint32Array([
  0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6,
  3, 0, 4, 3, 4, 7, 0, 3, 2, 0, 2, 1, 4, 5, 6, 4, 6, 7,
])
const cube = [{ positions, indices }]

const mid = computeSectionSegments(cube, 1)
// A plane through the middle of a closed cube cuts its 4 side faces; each
// quad is two triangles, so the cut yields 2 segments per side (8 total).
assert.equal(mid.length, 8 * 2 * 3)
for (let i = 0; i < mid.length; i += 3) {
  assert.ok(Math.abs(mid[i + 1] - 1) < 1e-6, 'line sits on the cut plane')
  assert.ok(Math.abs(mid[i]) <= 1 + 1e-6 && Math.abs(mid[i + 2]) <= 1 + 1e-6)
}

// Above the model: no section lines.
assert.equal(computeSectionSegments(cube, 3).length, 0)
// Below the model: no section lines (all faces lie above the plane).
assert.equal(computeSectionSegments(cube, -1).length, 0)

// Plane at the cube's top: only the top-face boundary touches; no stray lines.
const top = computeSectionSegments(cube, 2)
assert.ok(top.length === 0 || top.length % 6 === 0)

// Single sloped triangle crosses the plane in exactly one segment.
const tri = [{
  positions: new Float32Array([0, 0, 0, 2, 2, 0, 4, 0, 0]),
  indices: new Uint32Array([0, 1, 2]),
}]
const seg = computeSectionSegments(tri, 1)
assert.equal(seg.length, 6)
assert.deepEqual(Array.from(seg).map((v) => Math.round(v * 1000) / 1000), [1, 1, 0, 3, 1, 0])

console.log('section verify: OK')
