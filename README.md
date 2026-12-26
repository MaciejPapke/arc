# Arc

**Browser-based parametric architecture studio** — the LLM talks, deterministic code owns every coordinate, IFC4 gets the model out, and one Three.js scene cuts it back into a floor plan.

> **Status (2026-12-26): in the chamber until the employment exit.** Repo is private and
> the Worker is deleted (`arc.maciejpapke.workers.dev` returns 404); nothing here is
> public. Re-launch steps: make the repo public and run `npm run deploy` in `frontend/`.

[Round-trip tests](backend/tests/test_ifc.py) · [Sample attributions](docs/SAMPLES.md)

![Arc box house — plan section at z = 1.20 m](docs/assets/plan.png)

## Step 1 — IFC round trip in the browser

Arc's typed schema (`backend/arc/schema.py`) is the source of truth. IFC is an
exchange format derived from it — never the internal model.

- **Export (own STEP writer):** `backend/arc/ifc.py` writes IFC4 STEP text from
  an Arc `Project`. `backend/arc/step.py` is Arc's own ISO 10303-21 reader/writer:
  no IfcOpenShell dependency at runtime.
- **Subset:** `IfcProject`, `IfcSite`, `IfcBuilding`, `IfcBuildingStorey`,
  `IfcWall`, `IfcSlab` (roofs are `PredefinedType=ROOF`), `IfcOpeningElement`,
  `IfcDoor`, `IfcWindow`, `IfcSpace` + `IfcRelAggregates`,
  `IfcRelContainedInSpatialStructure`, `IfcRelVoidsElement`,
  `IfcRelFillsElement`, property sets.
- **Real geometry, real voids:** walls are extruded rectangles on their
  centerlines (+ an `Axis` curve), openings are extruded voids hosted in the
  wall frame, doors/windows fill the voids, slabs/roofs/spaces are extruded from
  their schema polygons. IfcOpenShell sees the cavities subtracted from the
  walls (volume test in `backend/tests/test_ifc.py`).
- **Parametric intent survives:** IFC records the *result*, not Arc's intent, so
  each element also carries a small `Arc_PSet_*` property set with exact
  parameters and Arc ids. Standard geometry still renders in any IFC viewer;
  the psets make Arc → IFC → Arc lossless on the subset.
- **Import:** the browser viewer parses **any** IFC with
  [web-ifc](https://github.com/ThatOpen/engine_web-ifc) — Arc's own export, three
  public samples (IFC4 + IFC2X3), or a file you drag in. Arc's Python STEP reader
  imports the Arc-authored subset back into `Project` exactly
  (`import_ifc(export_ifc(p)) == p`, including a multi-storey project with room
  metadata, gable roof, offsets and apostrophes in names).
- **Clip plane → 2D plan:** one Three.js scene, two cameras. A horizontal clip
  plane at height `z` cuts the model in 3D; section lines come from
  triangle–plane intersection, and the Plan view is an orthographic top-down
  camera showing that section as a drawing. Drag the slider to move the cut.
- **Section masking (caps):** clipped solids are not left hollow. The GPU
  stencil buffer masks each cut boundary (back faces +1, front faces −1, cap
  plane drawn where stencil ≠ 0) per material class, so walls read as dark
  poche, windows/door leaves keep their class colour, and the CPU section lines
  draw the crisp boundary on top. No contour stitching needed for the fill.
- **Static deployment:** Cloudflare Worker built from `frontend/dist`; the viewer
  only needs static assets + WASM. The Worker is deleted while chambered (see
  status above); re-launch with `npm run deploy`.

### Demo

![Arc box house — clip plane sweep from 3D to plan](docs/assets/demo.gif)

| 3D view with clip plane at 1.20 m | Public IFC: KIT FZK-Haus plan (section caps) |
|---|---|
| ![Arc box house clipped in 3D](docs/assets/clip-3d.png) | ![FZK-Haus plan section in Arc](docs/assets/fzk-haus.png) |

## Try it

The hosted Worker is offline while chambered. Run the static viewer locally:

```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173
```

- Switch models with the tabs: **Arc box house** (written by Arc's backend),
  **IfcOpenHouse** (IFC4), **FZK-Haus** (IFC4), **Duplex apartment** (IFC2X3).
- **Open .ifc…** loads a local file (web-ifc parses it in the browser).
- Toggle **3D / Plan (2D)**; drag **Clip plane** height; untick it in 3D to see
  the full model.
- **Download Arc IFC** serves the backend-generated
  `samples/arc-box-house.ifc`.

Shareable deep links (same query params locally and on the Worker after relaunch):
[3D clip](http://localhost:5173/?model=arc&view=3d&cut=1.20) ·
[Plan](http://localhost:5173/?model=arc&view=plan&cut=1.20) ·
[FZK-Haus](http://localhost:5173/?model=fzk&view=3d&cut=1.60) ·
[Duplex plan](http://localhost:5173/?model=duplex&view=plan&cut=1.40)

## Architecture

```
backend/arc/
  schema.py     typed parametric schema (Pydantic) — the single source of truth
  engine.py     deterministic generation (box house, openings, …)
  geometry.py   pure geometry rules (lengths, areas, offsets, facts)
  law.py        Phase F spike: TEK17 rule extraction contract + PASS/FAIL/UNKNOWN check
  step.py       own ISO 10303-21 STEP text reader + writer
  ifc.py        IFC4 adapter: Project -> STEP text -> Project
  main.py       FastAPI shell: schema JSON, facts, IFC export/import

frontend/src/
  App.tsx       model tabs, upload, view switch, clip controls, stats
  IfcViewer.tsx web-ifc meshes -> Three.js scene, clip plane, stencil caps,
                3D + plan camera (plain THREE.WebGLRenderer, not R3F)
  section.ts    triangle-plane intersection -> plan section boundary lines
  PlanView.tsx  legacy Phase A R3F renderer (not mounted)
  geometry.ts   legacy Phase A schema->plan rules (tested by verify-geometry.ts)
  types.ts      Phase A TS mirror of schema types (PlanView/verify scripts)
```

The layering is **schema → pure engine → adapters (IFC, API) → UI**. IFC is
generated from the schema and read back through an adapter; the viewer renders
the IFC file (so what you see is the exchange file, not a separate rendering of
the schema).

### IFC mapping

| Arc schema | IFC4 entity | Notes |
|---|---|---|
| `Project` | `IfcProject` → `IfcSite` → `IfcBuilding` | `Arc_PSet_Project` carries project id + schema version |
| `Storey` | `IfcBuildingStorey` | elevation = `storey.z`; `Arc_PSet_Storey` |
| `Wall` | `IfcWall` (`SOLIDWALL`) | rectangle profile centered on centerline + `Axis` polyline; `Arc_PSet_Wall` |
| `Opening` (door) | `IfcOpeningElement` + `IfcDoor` | `IfcRelVoidsElement`, `IfcRelFillsElement`; `Arc_PSet_Opening` on the door |
| `Opening` (window) | `IfcOpeningElement` + `IfcWindow` | same chain, sill height honored; `Arc_PSet_Opening` on the window |
| `Room` | `IfcSpace` | aggregated under the storey; polygon extruded; `Arc_PSet_Room` |
| `Slab` | `IfcSlab` (`BASESLAB`) | polygon extruded by thickness; `Arc_PSet_Slab` |
| `Roof` | `IfcSlab` (`ROOF`) | keeps the export inside the declared subset; `Arc_PSet_Roof` (kind, slope, offset) |

GUIDs are deterministic (`uuid5` → 22-char IFC GlobalId), numbers use
shortest-round-trip STEP reals, and output is byte-stable for tests.

## Run and test

Backend (Python 3.12+; `ifc` extra is only for independent validation):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,ifc]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts\export_demo_ifc.py
.\.venv\Scripts\python.exe scripts\validate_ifc.py ..\frontend\public\samples\arc-box-house.ifc
```

`pytest` covers the golden house, the full IFC subset, exact round trips,
the public sample corpus via Arc's own STEP parser, the FastAPI export/import
endpoints, the Phase F TEK17 rule-extraction contract with a mock LLM
(`tests/test_law.py`), and (when `ifcopenshell` is installed) EXPRESS-rule
validation plus kernel wall volumes proving the voids are subtracted.

Frontend (Node 24+; `node` runs the `.ts` verify scripts directly):

```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173
npm run build
node scripts\verify-geometry.ts
node scripts\verify-section.ts
```

Start the backend only if you want the FastAPI endpoints
(`GET /projects/{id}/ifc`, `POST /ifc/import`, `POST /ifc/export`, plus
`/projects/{id}`, `/projects/{id}/facts`):

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn arc.main:app --port 8000
```

Deploy (static assets only; currently chambered - the Worker is deleted until
the employment exit):

```powershell
cd frontend
npm run deploy       # tsc + vite build + cf deploy ./dist -> arc.maciejpapke.workers.dev
```

## Limits and notes

- IFC stores the result, not parametric intent. Arc's intent lives in
  `Arc_PSet_*`; a third-party editor may keep the geometry but drop those psets,
  so the round trip is lossless only for Arc-authored files (or files that keep
  the psets).
- Arbitrary external IFCs render in the browser through web-ifc, but only the
  Arc-authored subset maps back into Arc's parametric `Project`; external files
  are not reverse-engineered into Arc schema.
- Roofs are exported as `IfcSlab` with `PredefinedType=ROOF` (inside the subset)
  rather than `IfcRoof`.
- The viewer skips `IfcSite` terrain and `IfcSpace` volumes so buildings stay
  legible in plan; sites are still present in the file.
- Phase A next step: **chat → MCP tool → schema edit loop** (schema, deterministic
  engine, IFC round trip and viewer are in place). Phase F rule extraction has
  a contract spike in `backend/arc/law.py` + `tests/test_law.py` (deterministic
  PASS/FAIL/UNKNOWN, three mock-LLM extractor strategies); certified TEK17 /
  ARCE rules are still later.
- `frontend/src/PlanView.tsx`, `geometry.ts` and `types.ts` are the legacy
  Phase A schema→plan renderer (not mounted); `verify-geometry.ts` still tests
  `geometry.ts`. The active viewer renders the IFC file with web-ifc +
  Three.js (`IfcViewer.tsx`).

## Sample files

`frontend/public/samples/` contains `arc-box-house.ifc` generated from the
backend, plus three unmodified public IFC samples. Sources, licences and
attribution are in [docs/SAMPLES.md](docs/SAMPLES.md).
