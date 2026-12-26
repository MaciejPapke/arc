# Agentic testing — Arc

How to test Arc as it develops.

## Automated tests

### Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

- `tests/test_golden.py` — box-house facts (perimeter, floor/room area), wall
  length, polygon area, opening attachment, missing-wall `KeyError`.
- `tests/test_ifc.py` — own STEP writer/parser values and rejection, IFC4
  subset export, exact Arc → IFC → Arc round trip (demo + rich 2-storey with
  gable roof, offsets and apostrophes + empty project), deterministic committed
  sample sync, public sample corpus via Arc's own STEP parser, FastAPI
  export/import endpoints, and (with the optional `ifc` extra) IfcOpenShell
  EXPRESS-rule validation + kernel wall volumes after opening voids.
- `tests/test_law.py` — Phase F TEK17 rule-extraction contract with a
  deterministic mock LLM (no network/model calls): shared `Rule`/`parse_rules`,
  deterministic `check()` PASS/FAIL/UNKNOWN, bad predicate raises, native /
  translate-then-extract / RAG extractors, golden verdicts.

Optional standalone IfcOpenShell validation:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\validate_ifc.py ..\frontend\public\samples\arc-box-house.ifc
```

### Frontend geometry and sectioning

```powershell
cd frontend
node scripts\verify-geometry.ts
node scripts\verify-section.ts
```

Requires Node 24+ (runs `.ts` directly via type stripping).

- `verify-geometry.ts` checks the Phase A rules in `src/geometry.ts` (used by
  the unmounted `PlanView.tsx`, not the active viewer): `wallAngle`,
  `wallSolids` (full wall, door gap + lintel, window sill + lintel, cut at
  1.2 m drops the lintel), `openingInfill` (door/window infill, clipped glass
  at the cut).
- `verify-section.ts` checks `computeSectionSegments` in `src/section.ts`
  (used by the active `IfcViewer.tsx`): cube cut at mid-height, empty cuts
  above/below, top-face plane, sloped triangle.

## Visual / rendering

Automated visual testing (Playwright screenshots + pixel checks) is **not**
currently used. Do not add it back without asking.

For rendering work, verify manually:

1. Start the frontend: `npm run dev` (from `frontend/`) → `http://localhost:5173`.
   The viewer is static: it does not need the backend. The hosted Worker is
   deleted while chambered, so test locally.
2. Optional backend (for the FastAPI IFC endpoints):
   `cd backend` then `.\.venv\Scripts\python.exe -m uvicorn arc.main:app --port 8000`.
   Vite proxies `/projects` and `/health` to port 8000.
3. Open the views and check:
   - `http://localhost:5173/?model=arc&view=3d&cut=1.2` — clipped 3D house.
   - `http://localhost:5173/?model=arc&view=plan&cut=1.2` — plan section.
   - `http://localhost:5173/?model=fzk&view=3d&cut=1.6` — public IFC4 sample.
   - switch tabs, drag the clip slider, toggle the clip checkbox, upload an
     `.ifc` file, and try a non-IFC file to see the error overlay.
4. `npm run build` must pass (prebuild syncs WASM, then `tsc -b && vite build`);
   `npm run deploy` ships `frontend/dist` with `cf deploy ./dist` (relaunch only —
   Worker currently deleted).
