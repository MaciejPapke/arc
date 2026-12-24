import { useCallback, useEffect, useRef, useState } from 'react'
import IfcViewer, { type Bounds, type ModelMeta, type ViewMode } from './IfcViewer'
import './App.css'

interface ModelDef {
  id: string
  label: string
  note: string
  url: string
  credit: string
}

const MODELS: ModelDef[] = [
  {
    id: 'arc',
    label: 'Arc box house',
    note: 'Arc export · IFC4',
    url: '/samples/arc-box-house.ifc',
    credit: 'Generated from Arc’s own schema (backend/arc/ifc.py)',
  },
  {
    id: 'openhouse',
    label: 'IfcOpenHouse',
    note: 'Public sample · IFC4',
    url: '/samples/ifc-openhouse.ifc',
    credit: 'IfcOpenHouse_IFC4.ifc — IfcOpenShell / web-ifc test files',
  },
  {
    id: 'fzk',
    label: 'FZK-Haus',
    note: 'Public sample · IFC4',
    url: '/samples/fzk-haus.ifc',
    credit: 'AC20-FZK-Haus.ifc — KIT / web-ifc test files',
  },
  {
    id: 'duplex',
    label: 'Duplex apartment',
    note: 'Public sample · IFC2X3',
    url: '/samples/duplex.ifc',
    credit: 'duplex.ifc — buildingSMART / web-ifc test files',
  },
]

function initialParams() {
  const params = new URLSearchParams(window.location.search)
  const rawModel = params.get('model')
  const model = rawModel === 'arc-box-house' ? 'arc' : rawModel ?? 'arc'
  const cutRaw = params.get('cut')
  const cut = cutRaw !== null && Number.isFinite(Number(cutRaw)) ? Number(cutRaw) : null
  return {
    model,
    view: params.get('view') === 'plan' ? ('plan' as const) : ('3d' as const),
    clip: params.get('clip') !== '0',
    cut,
  }
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

function App() {
  const initial = useRef(initialParams())
  const [selected, setSelected] = useState<string>(() => {
    const id = initial.current.model
    return MODELS.some((m) => m.id === id) ? id : 'arc'
  })
  const [uploadedName, setUploadedName] = useState<string | null>(null)
  const [uploadedBytes, setUploadedBytes] = useState<ArrayBuffer | null>(null)
  const [bytes, setBytes] = useState<ArrayBuffer | null>(null)
  const [modelKey, setModelKey] = useState<string>('')
  const [viewMode, setViewMode] = useState<ViewMode>(initial.current.view)
  const [clipEnabled, setClipEnabled] = useState<boolean>(initial.current.clip)
  const [sectionHeight, setSectionHeight] = useState<number>(1.2)
  const [bounds, setBounds] = useState<Bounds | null>(null)
  const [meta, setMeta] = useState<ModelMeta | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)
  const pendingCut = useRef<number | null>(initial.current.cut)

  // Fetch a built-in sample whenever it is selected.
  useEffect(() => {
    if (selected === 'upload') return
    const def = MODELS.find((m) => m.id === selected) ?? MODELS[0]
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    setMeta(null)
    setBounds(null)
    fetch(def.url, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status} loading ${def.url}`)
        return res.arrayBuffer()
      })
      .then((buffer) => {
        setBytes(buffer)
        setModelKey(`${def.id}:${Date.now()}`)
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        setError(err instanceof Error ? err.message : String(err))
        setLoading(false)
      })
    return () => controller.abort()
  }, [selected])

  const handleBounds = useCallback((next: Bounds, suggestedCut: number) => {
    setBounds(next)
    const requested = pendingCut.current
    pendingCut.current = null
    const chosen =
      requested !== null && Number.isFinite(requested)
        ? clamp(requested, next.min[2], next.max[2])
        : clamp(suggestedCut, next.min[2], next.max[2])
    setSectionHeight(chosen)
  }, [])

  const handleMeta = useCallback((next: ModelMeta) => {
    setMeta(next)
    setLoading(false)
    setError(null)
  }, [])

  const handleError = useCallback((message: string) => {
    setError(message)
    setLoading(false)
  }, [])

  const selectModel = (id: string) => {
    if (id === selected) {
      setError(null)
      return
    }
    pendingCut.current = null
    if (id === 'upload') {
      if (!uploadedBytes) return
      setBytes(uploadedBytes)
      setModelKey(`upload:${uploadedName ?? 'file'}:${Date.now()}`)
      setMeta(null)
      setBounds(null)
      setError(null)
      setLoading(true)
    }
    setSelected(id)
  }

  const onUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    try {
      const buffer = await file.arrayBuffer()
      const probe = new TextDecoder().decode(buffer.slice(0, 512))
      if (!probe.includes('ISO-10303-21')) {
        setError(
          'This file does not start with an ISO-10303-21 STEP header — it is not an IFC file.',
        )
        setLoading(false)
        return
      }
      pendingCut.current = null
      setUploadedName(file.name)
      setUploadedBytes(buffer)
      setSelected('upload')
      setBytes(buffer)
      setModelKey(`upload:${file.name}:${Date.now()}`)
      setMeta(null)
      setBounds(null)
      setError(null)
      setLoading(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setLoading(false)
    }
  }

  // Keep the URL shareable once a model has loaded.
  useEffect(() => {
    if (!bounds) return
    const params = new URLSearchParams()
    params.set('model', selected)
    if (viewMode === 'plan') params.set('view', 'plan')
    if (!clipEnabled) params.set('clip', '0')
    params.set('cut', sectionHeight.toFixed(2))
    window.history.replaceState(null, '', `${window.location.pathname}?${params.toString()}`)
  }, [bounds, selected, viewMode, clipEnabled, sectionHeight])

  const activeDef = MODELS.find((m) => m.id === selected)
  const credit =
    selected === 'upload'
      ? `Uploaded file — ${uploadedName ?? 'local IFC'}`
      : (activeDef?.credit ?? '')

  const minCut = bounds ? bounds.min[2] : 0
  const maxCut = bounds ? bounds.max[2] : 3
  const safeCut = clamp(sectionHeight, minCut, maxCut)
  const clipActive = viewMode === 'plan' || clipEnabled

  const stats = meta ? (
    <>
      <span className="pill">{meta.schema}</span>
      <span>
        {meta.counts.storeys} {meta.counts.storeys === 1 ? 'storey' : 'storeys'}
      </span>
      <span>{meta.counts.walls} walls</span>
      <span>{meta.counts.slabs} slabs</span>
      <span>{meta.counts.doors} doors</span>
      <span>{meta.counts.windows} windows</span>
      {meta.counts.spaces > 0 && <span>{meta.counts.spaces} spaces</span>}
      <span>{meta.triangles.toLocaleString()} tris</span>
    </>
  ) : (
    <span>Reading IFC…</span>
  )

  return (
    <div className="shell">
      <header>
        <div className="brand">
          <span className="mark">Arc</span>
          <span className="tag">IFC4 round trip</span>
        </div>
        <nav className="view-switch" aria-label="View mode">
          <button
            className={viewMode === '3d' ? 'active' : ''}
            onClick={() => setViewMode('3d')}
          >
            3D
          </button>
          <button
            className={viewMode === 'plan' ? 'active' : ''}
            onClick={() => setViewMode('plan')}
          >
            Plan (2D)
          </button>
        </nav>
        <a className="download" href="/samples/arc-box-house.ifc" download>
          Download Arc IFC
        </a>
      </header>

      <section className="model-bar">
        <div className="models" role="tablist" aria-label="IFC models">
          {MODELS.map((model) => (
            <button
              key={model.id}
              role="tab"
              aria-selected={selected === model.id}
              className={`model-btn ${selected === model.id ? 'active' : ''}`}
              onClick={() => selectModel(model.id)}
            >
              <b>{model.label}</b>
              <small>{model.note}</small>
            </button>
          ))}
          {uploadedName && (
            <button
              role="tab"
              aria-selected={selected === 'upload'}
              className={`model-btn ${selected === 'upload' ? 'active' : ''}`}
              onClick={() => selectModel('upload')}
            >
              <b>{uploadedName}</b>
              <small>Uploaded IFC</small>
            </button>
          )}
          <label className="upload-btn">
            Open .ifc…
            <input type="file" accept=".ifc,.IFC" onChange={onUpload} />
          </label>
        </div>
        <div className="stats">{stats}</div>
      </section>

      <main className="stage">
        <IfcViewer
          bytes={bytes}
          modelKey={modelKey}
          viewMode={viewMode}
          clipEnabled={clipEnabled}
          sectionHeight={safeCut}
          onMeta={handleMeta}
          onBounds={handleBounds}
          onError={handleError}
        />

        <div className="clip-panel">
          <label className="clip-toggle">
            <input
              type="checkbox"
              checked={clipActive}
              disabled={viewMode === 'plan'}
              onChange={(e) => setClipEnabled(e.target.checked)}
            />
            Clip plane
          </label>
          <input
            className="clip-slider"
            type="range"
            min={minCut}
            max={maxCut}
            step={0.01}
            value={safeCut}
            aria-label="Clip plane height"
            onChange={(e) => setSectionHeight(Number(e.target.value))}
          />
          <span className="clip-value">z = {safeCut.toFixed(2)} m</span>
          <span className="clip-hint">
            {viewMode === 'plan'
              ? 'horizontal section · orthographic plan'
              : clipEnabled
                ? 'horizontal section · orbit to inspect the cut'
                : 'full model'}
          </span>
        </div>

        <div className="credit">{credit}</div>

        {loading && (
          <div className="overlay">
            <div className="spinner" />
            <span>Loading IFC…</span>
          </div>
        )}
        {error && !loading && (
          <div className="overlay error-overlay">
            <strong>Could not load IFC</strong>
            <span>{error}</span>
            <button className="error-dismiss" onClick={() => setError(null)}>
              Dismiss
            </button>
          </div>
        )}
      </main>
    </div>
  )
}

export default App
