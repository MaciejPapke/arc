import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import {
  IfcAPI,
  IFCBUILDINGSTOREY,
  IFCDOOR,
  IFCDOORSTANDARDCASE,
  IFCOPENINGELEMENT,
  IFCOPENINGSTANDARDCASE,
  IFCROOF,
  IFCSITE,
  IFCSLAB,
  IFCSLABSTANDARDCASE,
  IFCSPACE,
  IFCWALL,
  IFCWALLELEMENTEDCASE,
  IFCWALLSTANDARDCASE,
  IFCWINDOW,
  IFCWINDOWSTANDARDCASE,
} from 'web-ifc'
import { computeSectionSegments, type SectionMesh } from './section'

export type ViewMode = '3d' | 'plan'

export interface Bounds {
  min: [number, number, number]
  max: [number, number, number]
}

export interface ModelMeta {
  schema: string
  counts: {
    walls: number
    slabs: number
    doors: number
    windows: number
    spaces: number
    storeys: number
  }
  triangles: number
  meshes: number
  loadMs: number
}

interface IfcViewerProps {
  bytes: ArrayBuffer | null
  modelKey: string
  viewMode: ViewMode
  clipEnabled: boolean
  sectionHeight: number
  onMeta: (meta: ModelMeta) => void
  onBounds: (bounds: Bounds, suggestedCut: number) => void
  onError: (message: string) => void
}

type CapClass = 'wall' | 'slab' | 'roof' | 'door' | 'window' | 'other'

interface CapGroup {
  color: number
  /** Render order of the stencil front/back passes; the cap plane follows at +1. */
  order: number
  stencilRoot: THREE.Group
  backMat: THREE.MeshBasicMaterial
  frontMat: THREE.MeshBasicMaterial
  capMat: THREE.MeshBasicMaterial
  capMesh: THREE.Mesh | null
}

interface Runtime {
  renderer: THREE.WebGLRenderer
  scene: THREE.Scene
  camera3d: THREE.PerspectiveCamera
  cameraPlan: THREE.OrthographicCamera
  activeCamera: THREE.Camera
  controls: OrbitControls | null
  modelGroup: THREE.Group
  grid: THREE.GridHelper | null
  sectionLines: THREE.LineSegments | null
  sectionMeshes: SectionMesh[]
  capRoot: THREE.Group
  capPlaneRoot: THREE.Group
  capGroups: Map<string, CapGroup>
  capPlaneGeometry: THREE.PlaneGeometry | null
  bounds: Bounds | null
  diag: number
  eps: number
  clipPlane: THREE.Plane
  materials: Map<number, THREE.MeshStandardMaterial>
  defaultMaterial: THREE.MeshStandardMaterial
  resizeObserver: ResizeObserver | null
}

const DEFAULT_BOUNDS: Bounds = { min: [0, 0, 0], max: [8, 6, 2.7] }

const WALL_COLOR = 0xd7dee8
const SLAB_COLOR = 0x9fb0c3
const ROOF_COLOR = 0x64748b
const DOOR_COLOR = 0xb7793f
const WINDOW_COLOR = 0x7cc4e8
const OTHER_COLOR = 0xaab7c6

const CLASS_COLORS = new Map<number, number>([
  [IFCWALL, WALL_COLOR],
  [IFCWALLSTANDARDCASE, WALL_COLOR],
  [IFCWALLELEMENTEDCASE, WALL_COLOR],
  [IFCSLAB, SLAB_COLOR],
  [IFCSLABSTANDARDCASE, SLAB_COLOR],
  [IFCROOF, ROOF_COLOR],
  [IFCDOOR, DOOR_COLOR],
  [IFCDOORSTANDARDCASE, DOOR_COLOR],
  [IFCWINDOW, WINDOW_COLOR],
  [IFCWINDOWSTANDARDCASE, WINDOW_COLOR],
])

// Slabs with PredefinedType ROOF (Arc's roof mapping) get the roof colour.
const ROOF_MATERIAL_KEY = -2

// Cap ("poche") colours for the clipped cross-section. Flat colours, one
// stencil group per class, so the cut reads like a drawing in plan.
const CAP_COLORS: Record<CapClass, number> = {
  wall: 0x475569,
  slab: 0x7f93a8,
  roof: 0x475569,
  door: 0xa96c38,
  window: 0x7cc4e8,
  other: 0x94a3b8,
}

function capClassFor(line: {
  type: number
  PredefinedType?: { value?: string }
}): CapClass {
  if (
    line.type === IFCWALL ||
    line.type === IFCWALLSTANDARDCASE ||
    line.type === IFCWALLELEMENTEDCASE
  ) {
    return 'wall'
  }
  if (line.type === IFCSLAB || line.type === IFCSLABSTANDARDCASE) {
    return line.PredefinedType?.value === 'ROOF' ? 'roof' : 'slab'
  }
  if (line.type === IFCROOF) return 'roof'
  if (line.type === IFCDOOR || line.type === IFCDOORSTANDARDCASE) return 'door'
  if (line.type === IFCWINDOW || line.type === IFCWINDOWSTANDARDCASE) return 'window'
  return 'other'
}

const SKIP_TYPES = new Set<number>([
  IFCOPENINGELEMENT,
  IFCOPENINGSTANDARDCASE,
  IFCSPACE,
  // Site terrain is context, not building: keeping it in the scene shrinks a
  // house to a speck and drowns the floor plan.
  IFCSITE,
])

let apiPromise: Promise<IfcAPI> | null = null

function getIfcApi(): Promise<IfcAPI> {
  if (!apiPromise) {
    apiPromise = (async () => {
      const api = new IfcAPI()
      api.SetWasmPath('/wasm/')
      await api.Init()
      return api
    })()
  }
  return apiPromise
}

function materialFor(rt: Runtime, key: number): THREE.MeshStandardMaterial {
  if (key !== ROOF_MATERIAL_KEY && !CLASS_COLORS.has(key)) return rt.defaultMaterial
  const existing = rt.materials.get(key)
  if (existing) return existing
  const isWindow = key === IFCWINDOW || key === IFCWINDOWSTANDARDCASE
  const color = key === ROOF_MATERIAL_KEY ? ROOF_COLOR : CLASS_COLORS.get(key)
  const material = new THREE.MeshStandardMaterial({
    color,
    roughness: isWindow ? 0.25 : 0.85,
    metalness: 0.0,
    side: THREE.DoubleSide,
    transparent: isWindow,
    opacity: isWindow ? 0.42 : 1.0,
    depthWrite: !isWindow,
  })
  rt.materials.set(key, material)
  return material
}

function createCapGroup(rt: Runtime, capClass: CapClass, order: number): CapGroup {
  const stencilBase = {
    depthWrite: false,
    depthTest: false,
    colorWrite: false,
    stencilWrite: true,
    stencilFunc: THREE.AlwaysStencilFunc,
    stencilRef: 0,
  }
  const backMat = new THREE.MeshBasicMaterial({
    ...stencilBase,
    side: THREE.BackSide,
    stencilFail: THREE.IncrementWrapStencilOp,
    stencilZFail: THREE.IncrementWrapStencilOp,
    stencilZPass: THREE.IncrementWrapStencilOp,
  })
  const frontMat = new THREE.MeshBasicMaterial({
    ...stencilBase,
    side: THREE.FrontSide,
    stencilFail: THREE.DecrementWrapStencilOp,
    stencilZFail: THREE.DecrementWrapStencilOp,
    stencilZPass: THREE.DecrementWrapStencilOp,
  })
  // Renders where the stencil is non-zero (= inside a cut solid), then writes
  // stencil 0 back so this group never contaminates the next material group.
  const capMat = new THREE.MeshBasicMaterial({
    color: CAP_COLORS[capClass],
    side: THREE.DoubleSide,
    stencilWrite: true,
    stencilRef: 0,
    stencilFunc: THREE.NotEqualStencilFunc,
    stencilFail: THREE.ReplaceStencilOp,
    stencilZFail: THREE.ReplaceStencilOp,
    stencilZPass: THREE.ReplaceStencilOp,
  })
  const stencilRoot = new THREE.Group()
  rt.capRoot.add(stencilRoot)
  return {
    color: CAP_COLORS[capClass],
    order,
    stencilRoot,
    backMat,
    frontMat,
    capMat,
    capMesh: null,
  }
}

/** Add the two stencil passes (back faces +1, front faces -1) for a solid. */
function addCapSolid(
  rt: Runtime,
  geometry: THREE.BufferGeometry,
  matrix: THREE.Matrix4,
  line: { type: number; PredefinedType?: { value?: string } },
): void {
  const capClass = capClassFor(line)
  let group = rt.capGroups.get(capClass)
  if (!group) {
    group = createCapGroup(rt, capClass, 1 + rt.capGroups.size * 2)
    rt.capGroups.set(capClass, group)
  }
  for (const material of [group.backMat, group.frontMat]) {
    const stencilMesh = new THREE.Mesh(geometry, material)
    stencilMesh.matrixAutoUpdate = false
    stencilMesh.matrix.copy(matrix)
    stencilMesh.matrixWorldNeedsUpdate = true
    stencilMesh.renderOrder = group.order
    group.stencilRoot.add(stencilMesh)
  }
}

/** Create the cap plane meshes once bounds (and the plane size) are known. */
function createCapPlanes(rt: Runtime, bounds: Bounds): void {
  if (rt.capPlaneGeometry) {
    rt.capPlaneGeometry.dispose()
    rt.capPlaneGeometry = null
  }
  const width = Math.max(bounds.max[0] - bounds.min[0], 0.1) * 1.4 + 2
  const height = Math.max(bounds.max[1] - bounds.min[1], 0.1) * 1.4 + 2
  const planeGeometry = new THREE.PlaneGeometry(width, height)
  rt.capPlaneGeometry = planeGeometry
  const cx = (bounds.min[0] + bounds.max[0]) / 2
  const cy = (bounds.min[1] + bounds.max[1]) / 2
  for (const group of rt.capGroups.values()) {
    const capMesh = new THREE.Mesh(planeGeometry, group.capMat)
    capMesh.renderOrder = group.order + 1
    capMesh.position.set(cx, cy, bounds.max[2])
    group.capMesh = capMesh
    rt.capPlaneRoot.add(capMesh)
  }
}

function clearModel(rt: Runtime): void {
  if (rt.sectionLines) {
    rt.modelGroup.remove(rt.sectionLines)
    rt.sectionLines.geometry.dispose()
    ;(rt.sectionLines.material as THREE.Material).dispose()
    rt.sectionLines = null
  }
  for (const group of rt.capGroups.values()) {
    rt.capRoot.remove(group.stencilRoot)
    if (group.capMesh) rt.capPlaneRoot.remove(group.capMesh)
    group.backMat.dispose()
    group.frontMat.dispose()
    group.capMat.dispose()
    group.stencilRoot.clear()
  }
  rt.capGroups.clear()
  rt.capRoot.clear()
  rt.capPlaneRoot.clear()
  rt.capPlaneGeometry?.dispose()
  rt.capPlaneGeometry = null
  for (const child of [...rt.modelGroup.children]) {
    rt.modelGroup.remove(child)
    if (child instanceof THREE.Mesh) {
      child.geometry.dispose()
    }
  }
  rt.sectionMeshes = []
  rt.bounds = null
}

function updateGrid(rt: Runtime, bounds: Bounds): void {
  if (rt.grid) {
    rt.scene.remove(rt.grid)
    rt.grid.geometry.dispose()
    const mat = rt.grid.material
    if (Array.isArray(mat)) mat.forEach((m) => m.dispose())
    else mat.dispose()
    rt.grid = null
  }
  const cx = (bounds.min[0] + bounds.max[0]) / 2
  const cy = (bounds.min[1] + bounds.max[1]) / 2
  const w = bounds.max[0] - bounds.min[0]
  const h = bounds.max[1] - bounds.min[1]
  const size = Math.max(w, h, rt.diag) * 2.4
  const grid = new THREE.GridHelper(size, 40, 0x475569, 0x334155)
  grid.rotation.x = Math.PI / 2
  grid.position.set(cx, cy, bounds.min[2] - rt.eps)
  const mat = grid.material
  const materials = Array.isArray(mat) ? mat : [mat]
  for (const m of materials) {
    m.transparent = true
    m.opacity = 0.35
    m.depthWrite = false
  }
  grid.visible = viewOf(rt) === '3d'
  rt.scene.add(grid)
  rt.grid = grid
}

// Current props are mirrored onto the runtime so the render loop can read
// them without re-creating the scene on every slider tick.
function viewOf(rt: Runtime): ViewMode {
  return rt.renderer.domElement.dataset.view === 'plan' ? 'plan' : '3d'
}

function fitPlanCamera(
  camera: THREE.OrthographicCamera,
  bounds: Bounds,
  aspect: number,
  diag: number,
): void {
  const cx = (bounds.min[0] + bounds.max[0]) / 2
  const cy = (bounds.min[1] + bounds.max[1]) / 2
  const cz = (bounds.min[2] + bounds.max[2]) / 2
  const bw = Math.max(bounds.max[0] - bounds.min[0], 0.1) * 1.16
  const bh = Math.max(bounds.max[1] - bounds.min[1], 0.1) * 1.16
  let viewW = bw
  let viewH = bh
  if (viewW / viewH < aspect) viewW = viewH * aspect
  else viewH = viewW / aspect
  const above = Math.max(10, diag * 2)
  camera.left = -viewW / 2
  camera.right = viewW / 2
  camera.top = viewH / 2
  camera.bottom = -viewH / 2
  camera.near = 0.01
  camera.far = above + diag * 4 + 10
  camera.zoom = 1
  camera.position.set(cx, cy, bounds.max[2] + above)
  camera.up.set(0, 1, 0)
  camera.lookAt(cx, cy, cz)
  camera.updateProjectionMatrix()
}

function fit3dCamera(
  camera: THREE.PerspectiveCamera,
  bounds: Bounds,
  aspect: number,
  diag: number,
): void {
  const cx = (bounds.min[0] + bounds.max[0]) / 2
  const cy = (bounds.min[1] + bounds.max[1]) / 2
  const cz = (bounds.min[2] + bounds.max[2]) / 2
  const fov = 45
  const radius = Math.max(diag / 2, 0.5)
  const dist = (radius / Math.sin((fov * Math.PI) / 360)) * 1.12
  const dir = new THREE.Vector3(-1.15, -1.65, 1.15).normalize()
  camera.fov = fov
  camera.aspect = aspect
  camera.near = Math.max(diag * 0.002, 0.01)
  camera.far = diag * 60 + 100
  camera.up.set(0, 0, 1)
  camera.position.set(cx, cy, cz).addScaledVector(dir, dist)
  camera.lookAt(cx, cy, cz)
  camera.updateProjectionMatrix()
}

function updateSectionLines(rt: Runtime, cut: number): void {
  if (rt.sectionLines) {
    rt.modelGroup.remove(rt.sectionLines)
    rt.sectionLines.geometry.dispose()
    ;(rt.sectionLines.material as THREE.Material).dispose()
    rt.sectionLines = null
  }
  if (!rt.sectionMeshes.length) return
  const positions = computeSectionSegments(rt.sectionMeshes, cut)
  if (!positions.length) return
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  const material = new THREE.LineBasicMaterial({ color: 0x0f172a })
  const lines = new THREE.LineSegments(geometry, material)
  // Keep lines on the kept side of the clip plane (web-ifc local Y = IFC Z)
  // and just above the cap planes so they draw over the filled section.
  lines.position.y = -rt.eps * 0.4
  lines.renderOrder = 1000
  rt.modelGroup.add(lines)
  rt.sectionLines = lines
}

function disposeRuntime(rt: Runtime): void {
  rt.renderer.setAnimationLoop(null)
  rt.resizeObserver?.disconnect()
  rt.controls?.dispose()
  clearModel(rt)
  if (rt.grid) {
    rt.scene.remove(rt.grid)
    rt.grid.geometry.dispose()
    const mat = rt.grid.material
    if (Array.isArray(mat)) mat.forEach((m) => m.dispose())
    else mat.dispose()
  }
  for (const material of rt.materials.values()) material.dispose()
  rt.defaultMaterial.dispose()
  rt.renderer.dispose()
  rt.renderer.domElement.remove()
}

export default function IfcViewer({
  bytes,
  modelKey,
  viewMode,
  clipEnabled,
  sectionHeight,
  onMeta,
  onBounds,
  onError,
}: IfcViewerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const runtimeRef = useRef<Runtime | null>(null)
  const [boundsState, setBoundsState] = useState<Bounds | null>(null)

  const viewRef = useRef(viewMode)
  const clipEnabledRef = useRef(clipEnabled)
  const sectionHeightRef = useRef(sectionHeight)
  const onMetaRef = useRef(onMeta)
  const onBoundsRef = useRef(onBounds)
  const onErrorRef = useRef(onError)
  viewRef.current = viewMode
  clipEnabledRef.current = clipEnabled
  sectionHeightRef.current = sectionHeight
  onMetaRef.current = onMeta
  onBoundsRef.current = onBounds
  onErrorRef.current = onError

  // Scene, renderer, lights and render loop: created once.
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      preserveDrawingBuffer: true,
      stencil: true,
    })
    renderer.autoClearStencil = true
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(container.clientWidth || 1, container.clientHeight || 1)
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.domElement.style.display = 'block'
    renderer.domElement.style.width = '100%'
    renderer.domElement.style.height = '100%'
    renderer.domElement.dataset.view = viewRef.current
    container.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(viewRef.current === 'plan' ? 0xf8fafc : 0x0b1220)

    const hemi = new THREE.HemisphereLight(0xffffff, 0x8fa3b8, 2.0)
    hemi.position.set(0, 0, 1)
    scene.add(hemi)
    const sun = new THREE.DirectionalLight(0xffffff, 2.6)
    sun.position.set(8, -10, 14)
    scene.add(sun)
    scene.add(new THREE.AmbientLight(0xffffff, 0.35))

    const camera3d = new THREE.PerspectiveCamera(45, 1, 0.01, 1000)
    const cameraPlan = new THREE.OrthographicCamera(-5, 5, 5, -5, 0.01, 1000)
    const clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), sectionHeightRef.current)

    const modelGroup = new THREE.Group()
    // web-ifc gives geometry in Y-up coordinates (x, z_ifc, -y_ifc). Rotate
    // the group so the scene is Z-up, matching IFC and the plan camera.
    modelGroup.rotation.x = Math.PI / 2
    scene.add(modelGroup)

    // Stencil passes share the modelGroup's local frame, so give them their own
    // identically-rotated root. Cap planes live in world space (Z-up).
    const capRoot = new THREE.Group()
    capRoot.rotation.x = Math.PI / 2
    capRoot.visible = false
    scene.add(capRoot)
    const capPlaneRoot = new THREE.Group()
    capPlaneRoot.visible = false
    scene.add(capPlaneRoot)

    const defaultMaterial = new THREE.MeshStandardMaterial({
      color: OTHER_COLOR,
      roughness: 0.85,
      metalness: 0.0,
      side: THREE.DoubleSide,
    })

    const rt: Runtime = {
      renderer,
      scene,
      camera3d,
      cameraPlan,
      activeCamera: camera3d,
      controls: null,
      modelGroup,
      grid: null,
      sectionLines: null,
      sectionMeshes: [],
      capRoot,
      capPlaneRoot,
      capGroups: new Map(),
      capPlaneGeometry: null,
      bounds: null,
      diag: 10,
      eps: 0.001,
      clipPlane,
      materials: new Map(),
      defaultMaterial,
      resizeObserver: null,
    }
    runtimeRef.current = rt

    const onResize = () => {
      const w = container.clientWidth || 1
      const h = container.clientHeight || 1
      renderer.setSize(w, h)
      const aspect = w / h
      const bounds = rt.bounds ?? DEFAULT_BOUNDS
      camera3d.aspect = aspect
      camera3d.updateProjectionMatrix()
      if (rt.activeCamera === cameraPlan) {
        fitPlanCamera(cameraPlan, bounds, aspect, rt.diag)
      }
    }
    const ro = new ResizeObserver(onResize)
    ro.observe(container)
    rt.resizeObserver = ro

    renderer.setAnimationLoop(() => {
      const view = viewRef.current
      const activeClip = view === 'plan' || clipEnabledRef.current
      const cut = sectionHeightRef.current
      clipPlane.constant = cut
      renderer.clippingPlanes = activeClip ? [clipPlane] : []
      rt.capRoot.visible = activeClip
      rt.capPlaneRoot.visible = activeClip
      if (activeClip) {
        for (const group of rt.capGroups.values()) {
          if (group.capMesh) group.capMesh.position.z = cut - rt.eps * 1.5
        }
      }
      if (rt.sectionLines) {
        rt.sectionLines.visible = activeClip
        const mat = rt.sectionLines.material as THREE.LineBasicMaterial
        mat.color.setHex(view === 'plan' ? 0x0f172a : 0x38bdf8)
      }
      rt.controls?.update()
      renderer.render(scene, rt.activeCamera)
    })

    return () => {
      disposeRuntime(rt)
      runtimeRef.current = null
    }
  }, [])

  // Load the current model bytes into the scene.
  useEffect(() => {
    const rt = runtimeRef.current
    if (!rt || !bytes) return
    let cancelled = false

    ;(async () => {
      try {
        const api = await getIfcApi()
        if (cancelled) return
        clearModel(rt)
        setBoundsState(null)
        const t0 = performance.now()
        const modelID = api.OpenModel(new Uint8Array(bytes))
        let closed = false
        const closeModel = () => {
          if (closed) return
          closed = true
          try {
            api.CloseModel(modelID)
          } catch {
            /* already closed */
          }
        }
        try {
          if (cancelled) {
            closeModel()
            return
          }
          const schema = api.GetModelSchema(modelID) || 'IFC'
          const countType = (type: number) => {
            try {
              return api.GetLineIDsWithType(modelID, type).size()
            } catch {
              return 0
            }
          }
          const storeyCount = countType(IFCBUILDINGSTOREY)
          const counts = {
            walls:
              countType(IFCWALL) +
              countType(IFCWALLSTANDARDCASE) +
              countType(IFCWALLELEMENTEDCASE),
            slabs: countType(IFCSLAB) + countType(IFCSLABSTANDARDCASE),
            doors: countType(IFCDOOR) + countType(IFCDOORSTANDARDCASE),
            windows: countType(IFCWINDOW) + countType(IFCWINDOWSTANDARDCASE),
            spaces: countType(IFCSPACE),
            storeys: storeyCount,
          }

          // Storey elevations give a reliable "ground floor" for the default
          // plan cut even when footings extend well below it.
          const elevations: number[] = []
          try {
            const ids = api.GetLineIDsWithType(modelID, IFCBUILDINGSTOREY)
            for (let i = 0; i < ids.size(); i++) {
              const storeyLine = api.GetLine(modelID, ids.get(i))
              const elev = storeyLine?.Elevation?.value
              if (typeof elev === 'number' && Number.isFinite(elev)) elevations.push(elev)
            }
          } catch {
            /* storey elevations are optional */
          }

          let triangles = 0
          let meshes = 0
          const bmin: [number, number, number] = [Infinity, Infinity, Infinity]
          const bmax: [number, number, number] = [-Infinity, -Infinity, -Infinity]
          const sectionMeshes: SectionMesh[] = []

          api.StreamAllMeshes(modelID, (mesh) => {
            const line = api.GetLine(modelID, mesh.expressID)
            if (!line || SKIP_TYPES.has(line.type)) return
            for (let i = 0; i < mesh.geometries.size(); i++) {
              const placed = mesh.geometries.get(i)
              const ifcGeometry = api.GetGeometry(modelID, placed.geometryExpressID)
              const verts = api.GetVertexArray(
                ifcGeometry.GetVertexData(),
                ifcGeometry.GetVertexDataSize(),
              )
              const indices = api.GetIndexArray(
                ifcGeometry.GetIndexData(),
                ifcGeometry.GetIndexDataSize(),
              )
              const vertexData = new Float32Array(verts)
              const indexData = new Uint32Array(indices)
              ifcGeometry.delete()
              if (!indexData.length) continue

              const geometry = new THREE.BufferGeometry()
              const interleaved = new THREE.InterleavedBuffer(vertexData, 6)
              geometry.setAttribute(
                'position',
                new THREE.InterleavedBufferAttribute(interleaved, 3, 0),
              )
              geometry.setAttribute(
                'normal',
                new THREE.InterleavedBufferAttribute(interleaved, 3, 3),
              )
              geometry.setIndex(new THREE.BufferAttribute(indexData, 1))

              const isRoofSlab =
                line.type === IFCSLAB && line.PredefinedType?.value === 'ROOF'
              const materialKey = isRoofSlab ? ROOF_MATERIAL_KEY : line.type
              const object = new THREE.Mesh(geometry, materialFor(rt, materialKey))
              const matrix = new THREE.Matrix4().fromArray(
                placed.flatTransformation as number[],
              )
              object.matrixAutoUpdate = false
              object.matrix.copy(matrix)
              object.matrixWorldNeedsUpdate = true
              rt.modelGroup.add(object)
              addCapSolid(rt, geometry, matrix, line)

              const e = matrix.elements
              const vertexCount = vertexData.length / 6
              const worldPos = new Float32Array(vertexCount * 3)
              for (let v = 0; v < vertexCount; v++) {
                const base = v * 6
                const lx = vertexData[base]
                const ly = vertexData[base + 1]
                const lz = vertexData[base + 2]
                const wx = e[0] * lx + e[4] * ly + e[8] * lz + e[12]
                const wy = e[1] * lx + e[5] * ly + e[9] * lz + e[13]
                const wz = e[2] * lx + e[6] * ly + e[10] * lz + e[14]
                worldPos[v * 3] = wx
                worldPos[v * 3 + 1] = wy
                worldPos[v * 3 + 2] = wz
                // web-ifc Y-up -> IFC Z-up: (x, y, z)_ifc = (X, -Z, Y)
                const ix = wx
                const iy = -wz
                const iz = wy
                if (ix < bmin[0]) bmin[0] = ix
                if (iy < bmin[1]) bmin[1] = iy
                if (iz < bmin[2]) bmin[2] = iz
                if (ix > bmax[0]) bmax[0] = ix
                if (iy > bmax[1]) bmax[1] = iy
                if (iz > bmax[2]) bmax[2] = iz
              }
              sectionMeshes.push({ positions: worldPos, indices: indexData })
              triangles += indexData.length / 3
              meshes++
            }
          })
          closeModel()
          if (cancelled) return
          if (!Number.isFinite(bmin[0]) || !Number.isFinite(bmax[0])) {
            throw new Error('IFC model has no renderable geometry')
          }
          const bounds: Bounds = { min: bmin, max: bmax }
          rt.sectionMeshes = sectionMeshes
          rt.bounds = bounds
          rt.diag =
            Math.hypot(bmax[0] - bmin[0], bmax[1] - bmin[1], bmax[2] - bmin[2]) || 1
          rt.eps = Math.max(0.0005, rt.diag * 0.00025)
          createCapPlanes(rt, bounds)
          updateGrid(rt, bounds)
          setBoundsState(bounds)
          const height = Math.max(bmax[2] - bmin[2], 0.1)
          const nonNegative = elevations.filter((v) => v >= 0)
          const ground =
            elevations.length > 0
              ? (nonNegative.length ? Math.min(...nonNegative) : Math.min(...elevations))
              : null
          const rawCut =
            ground !== null
              ? ground + 1.2
              : bmax[2] - Math.min(1.5, height * 0.35)
          const suggestedCut = Math.min(bmax[2], Math.max(bmin[2], rawCut))
          onBoundsRef.current(bounds, suggestedCut)
          onMetaRef.current({
            schema,
            counts,
            triangles,
            meshes,
            loadMs: performance.now() - t0,
          })
        } catch (err) {
          closeModel()
          throw err
        }
      } catch (err) {
        if (!cancelled) {
          clearModel(rt)
          onErrorRef.current(err instanceof Error ? err.message : String(err))
        }
      }
    })()

    return () => {
      cancelled = true
    }
  }, [bytes, modelKey])

  // Fit the active camera and swap controls when the view mode or model changes.
  useEffect(() => {
    const rt = runtimeRef.current
    const container = containerRef.current
    if (!rt || !container) return
    rt.controls?.dispose()
    rt.controls = null
    rt.renderer.domElement.dataset.view = viewMode
    rt.scene.background = new THREE.Color(viewMode === 'plan' ? 0xf8fafc : 0x0b1220)

    const bounds = boundsState ?? DEFAULT_BOUNDS
    const aspect = (container.clientWidth || 1) / (container.clientHeight || 1)
    const controls = new OrbitControls(
      viewMode === 'plan' ? rt.cameraPlan : rt.camera3d,
      rt.renderer.domElement,
    )
    const cx = (bounds.min[0] + bounds.max[0]) / 2
    const cy = (bounds.min[1] + bounds.max[1]) / 2
    const cz = (bounds.min[2] + bounds.max[2]) / 2

    if (viewMode === 'plan') {
      fitPlanCamera(rt.cameraPlan, bounds, aspect, rt.diag)
      rt.activeCamera = rt.cameraPlan
      controls.enableRotate = false
      controls.enableDamping = false
      controls.enablePan = true
      controls.enableZoom = true
      controls.screenSpacePanning = true
      controls.target.set(cx, cy, cz)
    } else {
      fit3dCamera(rt.camera3d, bounds, aspect, rt.diag)
      rt.activeCamera = rt.camera3d
      controls.enableRotate = true
      controls.enableDamping = true
      controls.dampingFactor = 0.08
      controls.enablePan = true
      controls.enableZoom = true
      controls.minDistance = rt.diag * 0.15
      controls.maxDistance = rt.diag * 6
      controls.target.set(cx, cy, cz)
    }
    controls.update()
    rt.controls = controls
    if (rt.grid) rt.grid.visible = viewMode === '3d'
  }, [viewMode, boundsState])

  // Recompute the plan section lines whenever the model or cut height changes.
  useEffect(() => {
    const rt = runtimeRef.current
    if (!rt || !boundsState) return
    updateSectionLines(rt, sectionHeight)
  }, [sectionHeight, boundsState, bytes])

  return <div ref={containerRef} className="viewer-canvas" />
}
