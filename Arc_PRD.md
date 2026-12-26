# Product Requirements Document: Arc — LLM-First Parametric Architecture Studio — v0.2

## 0. Session Handoff (read me first)

**One-paragraph pitch:** Arc is a browser-based, chat-first parametric architecture studio.
The architect talks to an LLM ("single family home on this address, 3 bedrooms, south-facing
garden"), the LLM plans and decides, and Arc's own deterministic parametric engine computes the
geometry. The result is an editable starting design — 2D plan + light 3D — grounded in curated
floor-plan precedent, continuously checked against building rules (compliance), and finished
with geometry-locked AI renders and walkthroughs. Output is open (IFC → Revit later). Simple to
the core, no Revit fluff, web zero-install, BYO model/render API keys (harness style).

**State (2026-12-25):** Phase A scaffold + Step 1 IFC4 round trip shipped; repo is private and
chambered, Worker deleted until relaunch (see `README.md`). `backend/` = FastAPI + own
parametric engine (`schema.py`, `geometry.py`, `engine.py`), own STEP writer/reader + IFC4
adapter (`step.py`, `ifc.py`), and a Phase F rule-extraction spike (`law.py`); `frontend/` =
Vite + React 19 static viewer (`IfcViewer.tsx` drives a plain Three.js scene; R3F is only
used by the unmounted legacy `PlanView.tsx`). Editor tech and backend stack are decided
(§4.4, §7). This document is the single source of truth; start at **Phase A step 3** (§9).

**Step 1 update (2026-12-24/25):** IFC4 round trip shipped (worker offline while chambered:
<https://arc.maciejpapke.workers.dev>) — own STEP writer/reader (`backend/arc/step.py`,
`backend/arc/ifc.py`), lossless Arc → IFC → Arc round-trip tests, browser viewer with web-ifc
+ clip plane + orthographic plan, then stencil section caps (commit ff4fd0a). See `README.md`
and `docs/SAMPLES.md`. IFC export is now an adapter derived from the schema; the schema stays
the source of truth. Also landed: Phase F rule-extraction contract spike (`backend/arc/law.py`,
`backend/tests/test_law.py`) with a deterministic mock LLM.

**Immediate next steps (Phase A, in order):**
1. ~~Pick the 2D editor tech and scaffold a monolith~~ — done: Three.js scene (plan =
   orthographic camera) + FastAPI backend; see §4.4.
2. ~~Implement the parametric domain schema + geometry rules~~ — done: `arc/schema.py`,
   `arc/geometry.py`, `arc/engine.py` with golden test `tests/test_golden.py` (prompt → model
   facts).
3. Wire the chat → MCP tool → schema → plan/editor loop (box-house vertical slice):
   conversational edits + direct manipulation on the same schema (Phase B/C prep).
4. ~~3D engine decision + IFC export~~ — done in Step 1: Three.js chosen (§4.4), own IFC4
   subset writer/reader + viewer with clip/plan/caps (`ff4fd0a`). Still deferred: real
   TEK17/ARCE compliance (Phase F; contract spike exists), renders (Phase G), full profile
   export. See §9.

---

## 1. Problem Statement

Architects spend their days inside heavyweight BIM tools (Revit, Archicad) whose complexity has
nothing to do with architecture — hundreds of buttons, worksets, view templates, and version
gymnastics stand between a thought and a building. The creative loop (brief -> sketch -> test
against code -> refine -> present) is slow and manual, and most design iterations die before
they are ever tried.

LLMs changed the interface economics: a model can hold a brief, a client, a site, a code, and a
firm's style in context, and converse. But an LLM cannot be trusted to compute geometry. The
winning move is therefore not "AI draws the building" but a studio where **the architect talks,
the LLM plans and decides, and deterministic engines compute and validate.**

Arc is that studio: early-to-schematic architecture. Every numeric guarantee comes from code,
not the model.

## 2. Product Concept

- The architect opens a project by speaking/writing: address, plot, client needs.
- Arc consults local laws and zoning for the plot; anything it cannot resolve it asks the
  architect to supply, with instructions on how to obtain it (**UNKNOWN is first-class**).
- The architect describes needs, optionally supplies firm style or ad-hoc inspiration.
- Arc generates a **starting parametric option** (massing, rooms, adjacencies, envelope,
  openings) grounded in established floor-plan resolutions from curated architectural precedent
  — an editable starting point, not a black box.
- The architect refines by *talking* ("widen the kitchen to the west", "move the entrance to the
  south facade") and by direct manipulation in the 2D/3D editor. Same underlying parametric model
  either way.
- Compliance is checked continuously against national building rules (starting with TEK17 via
  ARCE). Verdicts are PASS / FAIL / UNKNOWN with evidence — never a silent pass.
- Renders and walkthrough videos are generated from the parametric model with geometry-locked AI
  enhancement; users can pull their own accounts/APIs (harness style).
- Output is open: export to IFC (opens natively in Revit) comes later; Arc is the front of the
  pipeline, not a walled garden.

## 3. Market & Competitive Context (researched Aug 2026)

### 3.1 Direct landscape

| Product | What it does | Gap vs Arc |
|---|---|---|
| **Finch 3D** | Parametric floor plans + firm design systems + code compliance + BIM geometry | Closest overall; **no chat UI** |
| **Maket** | Most LLM-first chat floor-plan editor | Shallow on parametric rigor/compliance |
| **ArkDesign.AI** | Code-compliant US multifamily schematic (5,300+ users, patent) | No chat; US-only; multifamily focus |
| **Architechtures** | EU generative design → IFC download (150M m²) | Constraint-driven, not conversational |
| **TestFit** | Site feasibility; now MCP "prompt your plans in plain language" | Site/massing scale, not room-level |
| **Hypar** | Parametric design-as-platform (Keough of Dynamo) | Dev/platform-first, no chat |
| **qbiq** | Program-driven AI space planning → Revit/CAD (office fit-out) | CRE fit-out niche |
| **Established Revit/ArchiCAD add-ins** | Agentic assistants inside the authoring tool | Documentation automation, not generation |

**Key finding:** no shipping product combines **conversational LLM input → parametric geometry →
code-compliant → Revit-ready** in one loop. The gap Arc targets is real but Finch, Maket, and
TestFit-MCP are the three most likely to close it fastest.

### 3.2 Autodesk (the incumbent)

- **Revit 2026: zero AI. Revit 2027 (~Apr 2026): Autodesk Assistant = dockable panel, Tech
  Preview**, 6 MCP tool groups (Model Query, Export, Sheets, Rooms, Schedules, Element Ops).
  Does *task automation inside an existing model* (create views, sheets, schedules) — **it does
  not generate buildings from a brief.** Gated: Standard/Premium + English; community sentiment
  skeptical ("glorified help menu").
- **Revit Public MCP Server (Tech Preview):** lets external AI agents call Revit APIs. Strategic
  option: Arc could later **drive Revit via MCP** (export schema → generate Revit model) instead
  of only IFC — competitor as distribution channel.
- **Forma Building Design (GA Apr 2026):** cloud schematic-design env (facades, plans, units,
  LoD 200), free with Revit/AEC Collection, "Send to Revit" native push. Deterministic parametric
  automations, not LLM.
- **Forma Building Layout Explorer (BLE, Jun 2026, EXPERIMENTAL):** the nearest generative
  competitor. Its gaps (confirmed by hands-on reviews):
  - Input is a **form, not chat**: building massing + building type + structural material only —
    **no unit count/mix, no daylight target, no setbacks, no program, no natural language.**
  - Output = concept floor-plan layouts, **dimensions NOT guaranteed, not buildable BIM**,
    quality varies ("some outputs more useful than others").
  - **No code/zoning compliance checking anywhere.**
  - **US data residency only**, admin-gated, commercial Forma Site Design subscribers only.
  - Multifamily/mixed-use sweet spot — **not single-family**; weak on unusual geometry.
  - No side-by-side comparison confirmed in shipped build; no round-trip with Revit yet.

### 3.3 Whitespace & positioning

- Arc's wedge = **brief → buildable parametric concept**, with compliance + renders + simple web —
  exactly what Autodesk has not shipped and what the LLM-native startups lack the rigor for.
- **Moat = rule content (ARCE, TEK17/NO-PL) + front-of-pipeline UX**, not the LLM layer
  (commodity).
- **Watch items (threat clock):** BLE going GA and getting good; Finch adding chat; TestFit-MCP
  extending to room-level; Maket adding compliance. Speed of the vertical slice + pilot firms is
  the mitigation.

## 4. Architecture Decision

### 4.1 Source of truth: own typed parametric schema (simple geometry kernel)

**Decision: build our own simple, fully parametric geometry engine. No external geometry kernel
(no B-rep/booleans) for now.** IFC4 export/import shipped as an adapter on an own STEP
writer/reader (`backend/arc/step.py`, `backend/arc/ifc.py`); IfcOpenShell is not a runtime
dependency — only an optional independent validator (`ifc` extra) and reference for later
full-profile export.

Domain entities (v0):
- **Storey** = local coordinate system + z.
- **Wall** = segment (start, end) + thickness + height + layer assembly (later).
- **Room** = closed polygon + name/number + area constraint + adjacency list.
- **Slab / Roof** = polygon + thickness + offset.
- **Opening** (door/window) = hosted on a wall, carries **clear width/height** (semantic, not cut
  geometry).
- **Grid / massing** = optional top-level layout control.

Geometry rules are deterministic code (offsetting wall centerlines, corner trimming,
area computation, adjacency by shared edge). No boolean ops, no B-rep — openings are hosted
semantics. "The engine owns coordinates" is true **by construction**: the model IS the code.

The schema is JSON-able, versioned, validated (Pydantic/JSON-schema). **IFC, meshes, and reports
are all derived from it.** Nothing lives in a proprietary file format.

### 4.2 The LLM plans; deterministic engines execute

The model makes decisions (topology, program quantities, room adjacency, high-level dimensions,
intent) and calls narrow tools. A deterministic engine owns every coordinate, measurement, and
verdict. This is the pattern every successful 2025-26 LLM-CAD system converged on (MCP4IFC,
AIDL, RA-CAD, Sketch2BIM). **Freeform LLM geometry generation is a research artifact, not a
shipping mechanism.**

### 4.3 Arc is a harness for BIM/CAD (Odysseus-style)

```
┌────────────────────────── ARC HARNESS (agent loop · UI · memory) ────────────┐
│  multi-LLM (BYO keys: Anthropic/OpenAI/Gemini/local) · MCP client · session  │
└──────────────────────────────────────────────────────────────────────────────┘
        │  tool-calls (MCP)                  │  deterministic execution
        ▼                                    ▼
┌────────────── DOMAIN SERVICES (pluggable, contract-driven) ─────────────────┐
│  parametric geometry engine (own)  ·  viewer (2D first)  ·  compliance (ARCE)│
│  plan-corpus / precedent           ·  render (stills+video) · site/zoning    │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Harness:** reuse/evolve the existing odysseus-style agent harness (agent loop, MCP tool
  calling, memory, BYO model keys). Arc is the *domain kit* (tools + schema + UI) on top.
- **Microservices = concept, monolith-first = reality:** one codebase with clean, swappable
  module boundaries behind interfaces; extract independent services only when one needs its own
  scaling (e.g. the render job queue). Avoid the solo-dev DevOps tax.
- **Third-party services throughout:** LLM planning, AI rendering/video, and 3D-asset generation
  come from existing providers via APIs (see §11). Never build in-house what a commodity API does
  better.

### 4.4 Viewer: single Three.js scene; plan = orthographic camera (DECIDED 2026-09-19)

- **Decision: no separate 2D editor.** The floor plan is an **orthographic top-down camera on
  the same Three.js scene** as the 3D view. One scene graph, one source of geometry, zero
  2D/3D drift — the plan and the model are the same objects. This maximizes 2D↔3D interop (the
  explicit requirement) and keeps "the engine owns coordinates *by construction*" true.
  Konva/Fabric/SVG were rejected: a second drawing surface would create a parallel geometry
  representation that can disagree with the model.
- **Stack (chosen, "learn it as we go" per ARC-2):** Vite + React 19 + TypeScript +
  **Three.js** (`three`). Plain Three.js scene in the active viewer
  (`IfcViewer.tsx` uses `THREE.WebGLRenderer` directly); R3F v9 (`@react-three/fiber` +
  `@react-three/drei`) remains in `frontend/package.json` only for the unmounted
  Phase A `PlanView.tsx`. React is pinned to `~19.2.8` because R3F 9.7 peer-caps react
  `<19.3`.
- **Plan annotations** (dimensions, room labels) render via drei `Text`/`Line` or an HTML
  overlay (`Html`/CSS2DRenderer) — not a separate SVG layer.
- **3D engine — settled: Three.js.** The active viewer (`IfcViewer.tsx`) drives a plain
  `THREE.WebGLRenderer` scene; R3F v9 (`@react-three/fiber` + `@react-three/drei`) remains
  installed only for the unmounted legacy `PlanView.tsx`. Rejected as primary: Babylon.js
  (smaller AEC ecosystem), Godot (desktop .exe, not zero-install web), pyvista/trimesh
  (dev-only previews), Blender/bpy (only if in-house photoreal is wanted before external APIs).
- **Later (interop beyond the IFC subset): That Open Components** (`@thatopen/components`)
  — BIM-on-Three (dimensions, DXF export, floorplan navigation) drops in without a
  rewrite since it is Three-based.
- **Distribution = web, zero-install** (free-trial strategy; architects trial in-browser).

## 5. Personas

- **Independent Architect / Small Studio (primary):** brief to buildable concept fast, stay
  code-aware, present believable renders without a render team.
- **Computational Designer:** extends the parametric domain model and rule packs without writing
  low-level code for every new constraint.
- **Client-facing Architect:** produces option sets and visuals quickly for client review rounds.

## 6. Functional Requirements

### 6.1 Conversation & Brief
- **FR-01 Conversational project intake:** address, plot, client needs, constraints in natural
  language; structured into the project schema.
- **FR-02 Context & site layer:** lookup of local laws/zoning for the address; data gaps →
  explicit **UNKNOWN + ask-the-architect** (with instructions to obtain the data) — never
  fabricated assumptions.
- **FR-03 Brief → parametric brief:** client needs mapped to program quantities (rooms, areas,
  adjacencies, circulation) as typed constraints.

### 6.2 Generation & Editing
- **FR-04 Starting option generation:** LLM emits *decisions* (program, adjacency graph,
  topology, high-level params); the deterministic engine resolves geometry from the schema.
  Result: editable room layout + envelope + openings.
- **FR-05 Plan-corpus grounding:** generation draws on a curated library of established
  floor-plan resolutions (single-family, duplex, etc.), not free-form invention.
- **FR-06 Conversational editing:** "widen the kitchen to the west" → MCP tool calls that mutate
  the schema; geometry recomputed deterministically. No coordinate guessing by the model.
- **FR-07 Direct manipulation:** move/resize/rotate in the editor writes the same schema; both
  channels stay in sync.
- **FR-08 Style & inspiration:** firm style sheets, mood references, and ad-hoc inspirations
  inform material/typology/materialization choices in model and render pass.

### 6.3 Validation & Compliance
- **FR-09 Compliance checking (ARCE integration, later):** model facts checked against rule packs
  (TEK17 preaccepted first, then SIMBA/NS 8360, then PL WT 2021). Three-valued verdict
  **PASS / FAIL / UNKNOWN** with rule citations, expected vs actual, and evidence references.
- **FR-10 UNKNOWN is first-class:** unresolved data → UNKNOWN with reasons, never a silent pass.
  False-pass rate on golden traps = 0 (hard gate).
- **FR-11 Golden datasets:** verified brief → model facts → verdict quadruples gate releases.

### 6.4 Editor & Presentation
- **FR-12 2D plan editor (Phase A):** render walls/rooms/openings/dimensions from the schema;
  click-to-select, move/resize; findings link to elements (later). Status (2026-12-25): Step 1
  ships plan view as an orthographic camera on the IFC scene (clip plane, section caps);
  schema-direct editing/selection still open.
- **FR-13 3D view:** extrusion preview of the same schema (engine per §4.4). Step 1 ships the
  3D IFC viewer (`IfcViewer.tsx`); editable schema-direct 3D remains later.
- **FR-14 AI renders (later):** geometry-locked style transfer from the model — the model is the
  source of truth; AI owns materials/lighting/context, never geometry.
- **FR-15 Walkthrough video (later):** camera path derived from the model; cinematic enhancement
  via video-LLM APIs (first/last-frame conditioned) with deterministic fallback (encoded frames).

### 6.5 Exchange & Delivery
- **FR-16 Export (partial, Step 1):** IFC4 subset export/import shipped via own STEP
  writer/reader derived from the schema (`arc/ifc.py`); still later: full-profile IFC via
  IfcOpenShell if needed, report document, BCF, and the IDS of applied rules. IFC is the
  exchange format — never the internal source of truth.
- **FR-17 BYO accounts:** users plug their own LLM/render/3D-asset API keys (harness style); Arc
  never eats inference cost at scale.

## 7. Technical Decisions

- **Geometry kernel:** our own simple parametric engine (§4.1). **No external geometry
  kernel / no runtime IfcOpenShell dependency**; IFC4 subset writer/reader is own code
  (`arc/step.py`, `arc/ifc.py`), IfcOpenShell optional (`ifc` extra) for validation only.
- **Viewer stack (Step 1):** plain Three.js scene inside React (`IfcViewer.tsx`); web-ifc
  parses and triangulates IFC in the browser. R3F/drei remain only for the legacy
  `PlanView.tsx`.
- **LLM contract:** structured output only (Pydantic/JSON-schema, grammar-constrained where
  possible). Tools are narrow MCP functions, e.g.: `create_project`, `set_address`, `add_storey`,
  `place_wall`, `place_opening`, `set_room_area`, `move_element`, `query_scene`, `check_rule`,
  `render_still`, `make_walkthrough`, `export_ifc`. Validation + retry loop on every call.
- **Deterministic validation loop:** execute → render → check (geometry/compliance) → feed
  critique back → iterate, with a human-in-the-loop gate before anything is "final".
- **Rules content:** LLM extracts rule intent from regulation text; the deterministic engine owns
  measurement and verdict. Free official data sources: dibk.no, SIMBA, BIM Standard PL.
- **Monolith-first** with pluggable boundaries (§4.3).
- **Three-valued verdicts are mandatory** across compliance and data resolution.
- **Editor tech (decided 2026-09-19):** single Three.js scene, plan = orthographic camera, no
  separate 2D editor (§4.4). Implementation note (Step 1): `IfcViewer.tsx` drives plain Three.js
  directly; R3F/drei are only used by the unmounted legacy `PlanView.tsx`.
- **Backend stack (decided 2026-09-19):** FastAPI + Pydantic v2 + uvicorn (matches the odysseus
  harness for Phase C reuse).

## 8. Success Metrics

- **Brief-to-first-editable-plan:** median < 10 minutes from conversational brief.
- **Edit convergence:** % of conversational edits that mutate the schema and re-render in < 5 s
  without violating constraint solve; target > 90% on the golden edit set.
- **False-pass rate on golden compliance traps = 0** (hard gate, ARCE).
- **UNKNOWN rate bounded:** < 20% of checked rules on real projects; each UNKNOWN resolvable to a
  specific missing input.
- **Export fidelity (IFC4 subset ships in Step 1; full export later):** Arc → IFC → Arc round
  trips are exact on the subset; generated IFC opens in Revit without manual repair on 100% of
  golden models (golden Revit test + full-profile export later).
- **Renders (when they ship):** still + walkthrough per project under cost targets
  (< ~$1 / still, < ~$4 / 10 s walkthrough via third-party APIs), geometry-locked.

## 9. Phases

- **Phase A — Vertical slice (single Three.js scene, own geometry):** chat → parametric box house
  (walls, slab, roof, doors, windows) → plan editor (orthographic camera) → schema round trip.
  Golden test: prompt → expected model facts. Status (2026-12-25): engine + golden test, IFC4
  round trip, browser viewer (3D + plan + clip + stencil caps) done; chat → MCP tool → schema
  edit loop still open. IFC export shipped early in Step 1; compliance still Phase F. Target:
  days.
- **Phase B — Domain schema + edit loop:** conversational + direct-manipulation editing of the
  schema; structured output + validation + retry; richer entities (rooms, adjacencies).
- **Phase C — Conversation engine:** MCP tool layer, multi-step planning, critique loop,
  human-in-the-loop gates, memory across sessions.
- **Phase D — Context & site layer:** address/plot intake, law/zoning data adapters, gap
  detection → UNKNOWN + ask-the-architect.
- **Phase E — Plan-corpus & precedents:** curated floor-plan resolutions integrated into
  generation (FR-04/FR-05).
- **Phase F — Compliance (ARCE) + export:** model facts → PASS/FAIL/UNKNOWN with evidence;
  findings linked in the editor; report/BCF/IDS export; IFC export path. Status (2026-12-25):
  contract spike landed early in `backend/arc/law.py` + `tests/test_law.py` (three mock-LLM
  extractor strategies funnel into one `Rule`; deterministic `check()`; IFC4 subset export
  ships from Step 1); real TEK17/ARCE rules and report/BCF/IDS remain later.
- **Phase G — Render pipeline:** geometry-locked stills (FR-14) + walkthrough video (FR-15),
  deterministic fallback first.
- **Phase H — Packaging & GTM:** BYO accounts, free scan → per-check → seat SaaS, 3 design-partner
  pilot firms.

## 10. Removed / Relegated

- **Freeform LLM geometry generation** → not a shipping mechanism; research artifact only.
- **External geometry kernel (IfcOpenShell as authority)** → our own parametric engine owns
  geometry; IFC4 subset export/import is own STEP code (`arc/step.py`, `arc/ifc.py`);
  IfcOpenShell is optional validation only (`ifc` extra).
- **Separate 2D editor / 3D-first viewer** → one Three.js scene; plan and 3D are two cameras
  on the same geometry (§4.4). Shipped in Step 1 (`IfcViewer.tsx`).
- **Full BIM/construction-documentation parity** → Revit remains the documentation endpoint (via
  IFC); Arc owns the front of the pipeline.
- **Text-to-3D for building geometry** → visual concept only; usable for props/furniture
  (Meshy/Tripo class), never the envelope.
- **Multi-user collaboration / CDE** → deferred until the single-user loop is proven.
- **Parallel rule packs beyond TEK17** → SIMBA/NS 8360 and PL WT 2021 after TEK17 lands.

## 11. Building Blocks & Third-Party Services

| Piece | Source | Role |
|---|---|---|
| **ARCE** (existing repo `TEK17-tester/`) | own | Compliance engine (Phase F later): LLM-extracts rules, deterministic engine measures, PASS/FAIL/UNKNOWN, golden datasets, fact contract (FactBus), IFC viewer wiring. Arc's side contract spike is `backend/arc/law.py` (mock LLM) |
| **odysseus** (existing repo `odysseus/`) | own | Agent harness (Phase C later): agent loop, MCP client, multi-LLM, BYO keys — the base of Arc's harness |
| IfcOpenShell | open (LGPL) | Optional validation only (`ifc` extra) + reference for later full-profile export; Arc writes the IFC4 subset itself (`arc/step.py`, `arc/ifc.py`) |
| web-ifc / That Open engine | open (MPL-2.0) | Used in Step 1: active in-browser IFC parsing/triangulation |
| Three.js / Babylon.js / R3F / Godot | open | Three.js chosen and shipped (plain scene in `IfcViewer.tsx`; R3F/drei only for legacy `PlanView.tsx`) |
| Konva / Fabric / plain Canvas-SVG | open | Rejected for the 2D plan editor (§4.4) — plan is an orthographic camera on the same scene |
| Manifold-WASM | open (Apache-2.0) | Optional in-browser booleans/preview (later) |
| Luma (uni-1, Ray) / Kling / Veo | API, BYO | Geometry-locked stills + walkthrough video (~$0.04/img; ~$0.30–3.60/5–10 s video) |
| ComfyUI + Flux/ControlNet | open / self-host | Cheapest AI restyle + upscale (~$0.01–0.03/img on cloud GPU, or local) |
| Meshy / Tripo / Rodin | API, BYO | Props/furniture 3D assets only |
| UpCodes (US) etc. | API | Reference for future US code layers |

## 12. Research Appendix (key facts for new sessions)

- **Why LLM ≠ geometry:** BIM-Edit benchmark — best LLM 49.5%, fully solves <3.4% of IFC-edit
  tasks; LEGO-Puzzles → 0% at 8 assembly steps; AIDL (UW/Snap): LLMs fail spatial reasoning and
  long-range planning; a **solver-aided DSL beats OpenSCAD** for LLM generation. Full freeform
  generation is not viable; constrained-parameter + solver + validation loop is the converged
  SOTA pattern.
- **Valid IFC from an LLM already works in research** — always through tool-use on IfcOpenShell
  (MCP4IFC, LlamaCAD), never raw geometry. We deliberately skip this for v0 (own engine); Step 1's
  export is deterministic schema→IFC through own STEP code, with IfcOpenShell kept as optional
  validation only.
- **Proven stack reference (research):** IfcOpenShell `api` layer + Three.js/web-ifc +
  MCP tools; vertical slice prompt→house→viewer→Revit-IFC is days of work, $0 licensing. Arc's
  Step 1 followed the Three.js/web-ifc part with an own schema→IFC writer instead of IfcOpenShell.
- **Renders/video reality:** no text-to-video consumes a 3D mesh directly. Correct pattern:
  render our own frames (deterministic) → AI restyle depth-locked → optional video-LLM
  enhancement with first/last-frame conditioning. Deterministic fallback (ffmpeg) is always
  available and $0.
- **Forma BLE threat clock:** experimental, form-only input, no program, no compliance, US-only,
  multifamily focus — but it validates the concept and could improve fast. Finch/Maket/TestFit-MCP
  are the LLM-native risk.
