/**
 * Plan section lines: intersect every model triangle with a horizontal plane.
 *
 * Geometry from web-ifc is in Y-up coordinates (x, z_ifc, -y_ifc), so a plan
 * cut at IFC elevation ``cut`` is the plane ``y = cut``. The output is a flat
 * array of line-segment endpoints for THREE.LineSegments.
 */

export interface SectionMesh {
  /** World-space vertex positions in web-ifc's Y-up frame (3 floats each). */
  positions: Float32Array
  indices: Uint32Array
}

type P3 = [number, number, number]

function span2(p: P3, q: P3): number {
  const dx = p[0] - q[0]
  const dy = p[1] - q[1]
  const dz = p[2] - q[2]
  return dx * dx + dy * dy + dz * dz
}

export function computeSectionSegments(
  meshes: readonly SectionMesh[],
  cut: number,
): Float32Array {
  const out: number[] = []

  for (const { positions, indices } of meshes) {
    for (let t = 0; t + 2 < indices.length; t += 3) {
      const ia = indices[t] * 3
      const ib = indices[t + 1] * 3
      const ic = indices[t + 2] * 3
      const a: P3 = [positions[ia], positions[ia + 1], positions[ia + 2]]
      const b: P3 = [positions[ib], positions[ib + 1], positions[ib + 2]]
      const c: P3 = [positions[ic], positions[ic + 1], positions[ic + 2]]

      const da = a[1] - cut
      const db = b[1] - cut
      const dc = c[1] - cut
      const ina = da <= 0
      const inb = db <= 0
      const inc = dc <= 0

      // All three vertices on one side (or all on the plane): no cut.
      if (ina === inb && inb === inc) continue

      const pts: P3[] = []
      const intersect = (p: P3, q: P3, dp: number, dq: number) => {
        const denom = dp - dq
        const u = Math.abs(denom) < 1e-15 ? 0 : dp / denom
        pts.push([
          p[0] + (q[0] - p[0]) * u,
          p[1] + (q[1] - p[1]) * u,
          p[2] + (q[2] - p[2]) * u,
        ])
      }
      if (ina !== inb) intersect(a, b, da, db)
      if (inb !== inc) intersect(b, c, db, dc)
      if (inc !== ina) intersect(c, a, dc, da)

      if (pts.length === 2) {
        if (span2(pts[0], pts[1]) > 1e-16) {
          out.push(...pts[0], ...pts[1])
        }
      } else if (pts.length > 2) {
        // A vertex lies exactly on the plane; take the widest pair.
        let best = -1
        let bestPair: [P3, P3] | null = null
        for (let i = 0; i < pts.length; i++) {
          for (let j = i + 1; j < pts.length; j++) {
            const d2 = span2(pts[i], pts[j])
            if (d2 > best) {
              best = d2
              bestPair = [pts[i], pts[j]]
            }
          }
        }
        if (bestPair && best > 1e-16) {
          out.push(...bestPair[0], ...bestPair[1])
        }
      }
    }
  }
  return new Float32Array(out)
}
