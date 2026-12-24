"""IFC4 adapter tests: STEP writer/reader, lossless round trip, public corpus."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arc.ifc import export_ifc, import_ifc, inspect_ifc
from arc.main import app, demo_project
from arc.schema import (
    Opening,
    OpeningKind,
    Project,
    Roof,
    RoofKind,
    Room,
    Slab,
    Storey,
    Vec2,
    Wall,
)
from arc.step import Enum, Ref, StepSyntaxError, StepWriter, fmt_real, parse_step

REPO = Path(__file__).resolve().parents[2]
SAMPLES = REPO / "frontend" / "public" / "samples"
SUBSET_TYPES = {
    "IFCPROJECT",
    "IFCSITE",
    "IFCBUILDING",
    "IFCBUILDINGSTOREY",
    "IFCWALL",
    "IFCSLAB",
    "IFCOPENINGELEMENT",
    "IFCDOOR",
    "IFCWINDOW",
    "IFCSPACE",
    "IFCRELCONTAINEDINSPATIALSTRUCTURE",
    "IFCRELVOIDSELEMENT",
    "IFCRELFILLSELEMENT",
    "IFCRELAGGREGATES",
}


def test_step_writer_and_parser_roundtrip_values():
    w = StepWriter()
    ref = w.add(
        "IFCTEST",
        Ref(2),
        None,
        12,
        0.1,
        1e-7,
        "O'Brien",
        Enum("AREA"),
        [1, 2.5],
    )
    text = w.text(filename="x.ifc")
    parsed = parse_step(text)
    assert parsed.schema == "IFC4"
    entity = parsed.entities[ref.id]
    assert entity.type == "IFCTEST"
    assert entity.args[0] == Ref(2)
    assert entity.args[1] is None
    assert entity.args[2] == 12
    assert entity.args[3] == 0.1
    assert entity.args[4] == 1e-7
    assert entity.args[5] == "O'Brien"
    assert fmt_real(0.1) == "0.1"
    assert fmt_real(8.0) == "8.0"


def test_step_parser_rejects_non_step_data():
    with pytest.raises(StepSyntaxError):
        parse_step("not a step file")


def test_demo_export_contains_required_subset():
    p = demo_project()
    text = export_ifc(p, filename="arc-box-house.ifc")
    step = parse_step(text)
    assert step.schema == "IFC4"
    types = {e.type for e in step.entities.values()}
    assert SUBSET_TYPES <= types

    info = inspect_ifc(text)["counts"]
    assert info == {
        "projects": 1,
        "sites": 1,
        "buildings": 1,
        "storeys": 1,
        "walls": 4,
        "slabs": 2,  # 1 base slab + 1 roof slab (PredefinedType ROOF)
        "doors": 1,
        "windows": 4,
        "spaces": 1,
        "openings": 5,
        "voids": 5,
        "fills": 5,
        "contained": 1,
        "aggregates": 4,
    }


def test_roundtrip_demo_project_is_lossless():
    p = demo_project()
    text = export_ifc(p)
    q = import_ifc(text)
    assert q.model_dump() == p.model_dump()
    # Exporting the imported model yields the same file (deterministic writer).
    assert export_ifc(q) == text


def test_roundtrip_rich_project_is_lossless():
    p = demo_project("p-rich")
    p.name = "O'Brien Annex"
    s1 = p.storeys[0]
    s1.z = 0.15
    s1.name = "Ground floor"
    room = s1.rooms[0]
    room.name = "Living & Kitchen"
    room.number = "1.2"
    room.area_target = 45.24
    room.adjacent_to = ["r-hall", "r-bed"]

    s2 = Storey(
        id="s2",
        name="Upper",
        z=3.1,
        walls=[
            Wall(
                id="w2-south",
                storey_id="s2",
                start=Vec2(x=-0.5, y=1.25),
                end=Vec2(x=3.75, y=1.25),
                thickness=0.25,
                height=2.7,
            ),
            Wall(
                id="w2-east",
                storey_id="s2",
                start=Vec2(x=3.75, y=1.25),
                end=Vec2(x=3.75, y=5.25),
                thickness=0.25,
                height=2.7,
            ),
        ],
        openings=[
            Opening(
                id="w2-win",
                wall_id="w2-south",
                kind=OpeningKind.window,
                position=1.75,
                clear_width=1.1,
                clear_height=1.3,
                sill_height=0.85,
            ),
            Opening(
                id="w2-door",
                wall_id="w2-east",
                kind=OpeningKind.door,
                position=1.2,
                clear_width=0.9,
                clear_height=2.1,
            ),
        ],
        rooms=[
            Room(
                id="r2-bed",
                storey_id="s2",
                name="Bedroom",
                number="2.1",
                polygon=[
                    Vec2(x=0.0, y=1.375),
                    Vec2(x=3.625, y=1.375),
                    Vec2(x=3.625, y=5.125),
                    Vec2(x=0.0, y=5.125),
                ],
                area_target=100.0,
                adjacent_to=["r-living"],
            )
        ],
        slabs=[
            Slab(
                id="slab-2",
                storey_id="s2",
                polygon=[
                    Vec2(x=-0.125, y=1.125),
                    Vec2(x=3.875, y=1.125),
                    Vec2(x=3.875, y=5.375),
                    Vec2(x=-0.125, y=5.375),
                ],
                thickness=0.28,
                offset=-0.04,
            )
        ],
        roofs=[
            Roof(
                id="roof-2",
                storey_id="s2",
                kind=RoofKind.gable,
                polygon=[
                    Vec2(x=-0.3, y=1.0),
                    Vec2(x=4.0, y=1.0),
                    Vec2(x=4.0, y=5.5),
                    Vec2(x=-0.3, y=5.5),
                ],
                thickness=0.35,
                offset=0.05,
                slope=0.6,
            )
        ],
    )
    p.storeys.append(s2)

    text = export_ifc(p, filename="rich.ifc")
    q = import_ifc(text)
    assert q.model_dump() == p.model_dump()

    info = inspect_ifc(text)["counts"]
    assert info["storeys"] == 2
    assert info["walls"] == 6
    assert info["doors"] == 2
    assert info["windows"] == 5
    assert info["spaces"] == 2
    # 4 IfcSlab entities: one base slab + one ROOF slab per storey.
    assert info["slabs"] == 4


def test_roundtrip_empty_project():
    p = Project(id="empty", name="Empty")
    q = import_ifc(export_ifc(p))
    assert q.model_dump() == p.model_dump()


def test_committed_demo_sample_matches_backend_export():
    sample = SAMPLES / "arc-box-house.ifc"
    assert sample.exists(), "run backend/scripts/export_demo_ifc.py"
    expected = export_ifc(demo_project(), filename="arc-box-house.ifc")
    assert sample.read_text(encoding="utf-8") == expected


PUBLIC_SAMPLES = {
    "ifc-openhouse.ifc": {
        "schema": "IFC4",
        "entities": 2885,
        "counts": {
            "projects": 1,
            "sites": 1,
            "buildings": 1,
            "storeys": 1,
            "walls": 4,
            "slabs": 2,
            "doors": 1,
            "windows": 5,
            "spaces": 0,
            "openings": 4,
            "voids": 4,
            "fills": 1,
            "contained": 13,
            "aggregates": 9,
        },
        "storeys": 1,
    },
    "fzk-haus.ifc": {
        "schema": "IFC4",
        "entities": 44249,
        "counts": {
            "projects": 1,
            "sites": 1,
            "buildings": 1,
            "storeys": 2,
            "walls": 13,
            "slabs": 4,
            "doors": 5,
            "windows": 11,
            "spaces": 7,
            "openings": 17,
            "voids": 17,
            "fills": 16,
            "contained": 2,
            "aggregates": 5,
        },
        "storeys": 2,
    },
    "duplex.ifc": {
        "schema": "IFC2X3",
        "entities": 38898,
        "counts": {
            "projects": 1,
            "sites": 1,
            "buildings": 1,
            "storeys": 4,
            "walls": 57,
            "slabs": 21,
            "doors": 14,
            "windows": 24,
            "spaces": 21,
            "openings": 50,
            "voids": 50,
            "fills": 38,
            "contained": 15,
            "aggregates": 9,
        },
        "storeys": 4,
    },
}


@pytest.mark.parametrize("name", sorted(PUBLIC_SAMPLES))
def test_public_sample_corpus_parses(name: str):
    sample = SAMPLES / name
    assert sample.exists(), f"missing public sample {sample}"
    info = inspect_ifc(sample.read_text(encoding="utf-8", errors="replace"))
    expected = PUBLIC_SAMPLES[name]
    assert info["schema"] == expected["schema"]
    assert info["entities"] == expected["entities"]
    assert info["counts"] == expected["counts"]
    assert len(info["storeys"]) == expected["storeys"]
    assert info["storeys"] == [s for s in info["storeys"] if s]


@pytest.mark.skipif(
    importlib.util.find_spec("ifcopenshell") is None,
    reason="ifcopenshell is optional (validation only): python scripts/validate_ifc.py",
)
def test_ifcopenshell_express_rules_and_kernel_geometry():
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.shape
    from ifcopenshell.validate import json_logger, validate

    text = export_ifc(demo_project())
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".ifc", delete=False, encoding="utf-8") as fh:
        fh.write(text)
        path = fh.name
    try:
        model = ifcopenshell.open(path)
        assert model.schema == "IFC4"
        logger = json_logger()
        validate(model, logger=logger, express_rules=True)
        assert not logger.statements, [getattr(s, "message", s) for s in logger.statements]

        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        volumes = {}
        for wall in model.by_type("IfcWall"):
            shape = ifcopenshell.geom.create_shape(settings, wall)
            volumes[wall.Name] = round(
                ifcopenshell.util.shape.get_volume(shape.geometry), 4
            )
        # Solid wall volumes after IfcOpenShell applies the real opening voids.
        assert volumes["w-south"] == pytest.approx(3.42)
        assert volumes["w-east"] == pytest.approx(2.592)
        assert volumes["w-north"] == pytest.approx(3.264)
        assert volumes["w-west"] == pytest.approx(2.592)
    finally:
        Path(path).unlink(missing_ok=True)


def test_api_ifc_export_and_import_roundtrip():
    client = TestClient(app)
    r = client.get("/projects/p1/ifc")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-step")
    assert "attachment" in r.headers["content-disposition"]

    imported = client.post("/ifc/import", content=r.text)
    assert imported.status_code == 200
    assert imported.json() == client.get("/projects/p1").json()

    exported = client.post("/ifc/export", json=imported.json())
    assert exported.status_code == 200
    assert exported.text == r.text

    bad = client.post("/ifc/import", content="not an ifc file")
    assert bad.status_code == 400
