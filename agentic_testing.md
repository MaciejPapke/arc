# Agentic testing — Arc

How to test Arc as it develops.

## Automated tests

### Backend

```sh
cd backend
.venv\Scripts\python.exe -m pytest
```

- `tests/test_golden.py` — box-house facts, wall length, polygon area, opening
  attachment, missing-wall error.
- `tests/test_ifc.py` — IFC4 subset export, exact Arc → IFC → Arc round trip
  (demo + rich multi-storey + empty project), deterministic sample sync,
  public sample corpus via Arc's own STEP parser, FastAPI export/import
  endpoints, and (with the optional `ifc` extra) IfcOpenShell EXPRESS-rule
  validation + kernel wall volumes after opening voids.
- `scripts\validate_ifc.py <file.ifc>` — standalone IfcOpenShell validation
  (0 EXPRESS errors, readable shapes, volumes).

### Frontend geometry and sectioning

```sh
cd frontend
node scripts/verify-geometry.ts
node scripts/verify-section.ts
```

`verify-geometry.ts` asserts `openingBox`, `wallOutline`, and
`wallSolidSegments` behavior. `verify-section.ts` asserts triangle–plane
section lines (`src/section.ts`): cube cut, empty cuts above/below, sloped
triangle.

## Visual / rendering

Automated visual testing (Playwright screenshots + pixel checks) is **not**
currently used. Do not add it back without asking.

For rendering work, verify manually:

1. Start the frontend: `npm run dev` (from `frontend/`) → `http://localhost:5173`.
   The viewer is static: it does not need the backend.
2. Optional backend (for the FastAPI IFC endpoints):
   `backend\.venv\Scripts\python.exe -m uvicorn arc.main:app --port 8000` (from `backend/`).
3. Open the views and check:
   - `http://localhost:5173/?model=arc&view=3d&cut=1.2` — clipped 3D house.
   - `http://localhost:5173/?model=arc&view=plan&cut=1.2` — plan section.
   - `http://localhost:5173/?model=fzk&view=3d&cut=1.6` — public IFC4 sample.
   - switch tabs, drag the clip slider, toggle the clip checkbox, upload an
     `.ifc` file, and try a non-IFC file to see the error overlay.
4. `npm run build` must pass (`tsc -b && vite build`); `npm run deploy` ships
   `frontend/dist` with `cf deploy ./dist`.
