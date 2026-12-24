import * as THREE from 'three'
import { Canvas } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei'
import type { Opening, Project, Vec2, Wall } from './types'
import { openingInfill, wallAngle, wallSolids } from './geometry'

export type ViewMode = '2d' | '3d'

const C = {
  wall: '#4a5568',
  slab: '#a0aec0',
  roof: '#2d3748',
  floor: '#e2e8f0',
  door: '#8b5e3c',
  glass: '#7dd3fc',
}

function shape(pts: Vec2[]): THREE.Shape {
  const s = new THREE.Shape()
  s.moveTo(pts[0].x, pts[0].y)
  for (let i = 1; i < pts.length; i++) s.lineTo(pts[i].x, pts[i].y)
  s.closePath()
  return s
}

function Extruded({ polygon, depth, z, color }: { polygon: Vec2[]; depth: number; z: number; color: string }) {
  return (
    <mesh position={[0, 0, z]}>
      <extrudeGeometry args={[shape(polygon), { depth, bevelEnabled: false }]} />
      <meshStandardMaterial color={color} side={THREE.DoubleSide} />
    </mesh>
  )
}

/** Wall from a 2-point exterior face line, offset inward by thickness, extruded up.
 *  One Z-rotation only; openings live in wall-local X (along) / Y (across) / Z (up). */
function Wall({ wall, openings, cut }: { wall: Wall; openings: Opening[]; cut: number }) {
  return (
    <group position={[wall.start.x, wall.start.y, 0]} rotation={[0, 0, wallAngle(wall.start, wall.end)]}>
      {wallSolids(wall, openings, cut).map((b, i) => (
        <mesh key={`s${i}`} position={[b.x, b.y, b.z]}>
          <boxGeometry args={[b.w, b.d, b.h]} />
          <meshStandardMaterial color={C.wall} />
        </mesh>
      ))}
      {openings.map((o) => {
        const b = openingInfill(wall, o, cut)
        if (!b) return null
        const door = o.kind === 'door'
        return (
          <mesh key={o.id} position={[b.x, b.y, b.z]}>
            <boxGeometry args={[b.w, b.d, b.h]} />
            <meshStandardMaterial color={door ? C.door : C.glass} transparent={!door} opacity={door ? 1 : 0.55} />
          </mesh>
        )
      })}
    </group>
  )
}

function Scene({ project, mode }: { project: Project; mode: ViewMode }) {
  const storey = project.storeys[0]
  if (!storey) return null
  const wallHeight = storey.walls[0]?.height ?? 2.4
  const cut = mode === '2d' ? 1.2 : Infinity

  return (
    <group>
      {storey.slabs.map((s) => (
        <Extruded key={s.id} polygon={s.polygon} depth={s.thickness} z={-s.thickness} color={C.slab} />
      ))}
      {storey.rooms.map((r) => (
        <Extruded key={r.id} polygon={r.polygon} depth={0.02} z={0.02} color={C.floor} />
      ))}
      {storey.walls.map((w) => (
        <Wall key={w.id} wall={w} openings={storey.openings.filter((o) => o.wall_id === w.id)} cut={cut} />
      ))}
      {mode === '3d' &&
        storey.roofs.map((r) => (
          <Extruded key={r.id} polygon={r.polygon} depth={r.thickness} z={wallHeight} color={C.roof} />
        ))}
    </group>
  )
}

export default function PlanView({ project, mode }: { project: Project; mode: ViewMode }) {
  const is2d = mode === '2d'
  return (
    <Canvas
      key={mode}
      orthographic={is2d}
      camera={
        is2d
          ? { position: [4, 3, 20], zoom: 42, near: 0.1, far: 1000, up: [0, 1, 0] }
          : { position: [14, 10, 12], near: 0.1, far: 1000, up: [0, 0, 1] }
      }
    >
      <ambientLight intensity={0.6} />
      <directionalLight position={[8, 6, 10]} intensity={1.2} />
      <Scene project={project} mode={mode} />
      <OrbitControls makeDefault enableRotate={!is2d} target={[4, 3, is2d ? 0 : 1.2]} />
    </Canvas>
  )
}
