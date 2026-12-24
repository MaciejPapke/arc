"""FastAPI shell exposing the parametric engine.

Phase A: minimal surface — a health check and a project endpoint that serves the
box house so the frontend can render the schema round trip. MCP tool layer
arrives in Phase C.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from .engine import add_opening, box_house
from .geometry import facts
from .ifc import export_ifc, import_ifc
from .schema import Opening, OpeningKind, Project

app = FastAPI(title="Arc", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def demo_project(project_id: str = "p1") -> Project:
    """Box house with a door and four windows, ready for plan + 3D rendering."""
    project = box_house(project_id=project_id)

    add_opening(
        project,
        Opening(id="d-front", wall_id="w-south", kind=OpeningKind.door,
                position=4.0, clear_width=1.0, clear_height=2.1),
    )
    for oid, position in [("win-n1", 2.0), ("win-n2", 6.0)]:
        add_opening(
            project,
            Opening(id=oid, wall_id="w-north", kind=OpeningKind.window,
                    position=position, clear_width=1.2, clear_height=1.2,
                    sill_height=0.9),
        )
    for oid, wall_id in [("win-e", "w-east"), ("win-w", "w-west")]:
        add_opening(
            project,
            Opening(id=oid, wall_id=wall_id, kind=OpeningKind.window,
                    position=3.0, clear_width=1.2, clear_height=1.2,
                    sill_height=0.9),
        )
    return project


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/projects/{project_id}", response_model=Project)
def get_project(project_id: str) -> Project:
    """Serve a generated box house (with openings) for the given id."""
    return demo_project(project_id=project_id)


@app.get("/projects/{project_id}/facts")
def get_project_facts(project_id: str) -> dict:
    """Derived model facts — the golden-test numbers, exposed to the UI."""
    return facts(demo_project(project_id=project_id))


@app.get("/projects/{project_id}/ifc")
def export_project_ifc(project_id: str) -> Response:
    """IFC4 export of the demo project (Arc schema -> STEP text)."""
    text = export_ifc(
        demo_project(project_id=project_id), filename=f"{project_id}.ifc"
    )
    return Response(
        content=text,
        media_type="application/x-step; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{project_id}.ifc"'
        },
    )


@app.post("/ifc/export", response_class=Response)
async def export_ifc_project(request: Request) -> Response:
    """Export any posted Arc Project JSON as IFC4."""
    try:
        project = Project.model_validate(await request.json())
        text = export_ifc(project, filename=f"{project.id}.ifc")
    except Exception as exc:  # pydantic or geometry validation error
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=text,
        media_type="application/x-step; charset=utf-8",
    )


@app.post("/ifc/import", response_model=Project)
async def import_ifc_file(request: Request) -> Project:
    """Import an Arc-authored IFC4 subset file (STEP text) back to schema."""
    text = (await request.body()).decode("utf-8", errors="replace")
    try:
        return import_ifc(text)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
