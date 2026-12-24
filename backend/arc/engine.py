"""Parametric generation entry points.

The deterministic engine builds geometry from high-level *decisions*. These are
what the LLM's tools ultimately call, and what the golden tests verify.
"""

from __future__ import annotations

from .schema import (
    Opening,
    OpeningKind,
    Project,
    Roof,
    Slab,
    Storey,
    Vec2,
    Wall,
)


def box_house(
    project_id: str = "p1",
    name: str = "Box House",
    *,
    width: float = 8.0,
    length: float = 6.0,
    wall_thickness: float = 0.2,
    wall_height: float = 2.4,
    slab_thickness: float = 0.3,
) -> Project:
    """Generate a single-storey rectangular box house.

    Wall centerlines sit on the outer rectangle boundary (0..width x 0..length);
    thickness protrudes half inward, half outward. The room and slab are the
    inward-offset interior, so their area is deterministic.
    """
    outer = [
        Vec2(x=0.0, y=0.0),
        Vec2(x=width, y=0.0),
        Vec2(x=width, y=length),
        Vec2(x=0.0, y=length),
    ]

    # Four walls, centerlines on the outer boundary.
    wall_defs = [
        ("w-south", outer[0], outer[1]),
        ("w-east", outer[1], outer[2]),
        ("w-north", outer[2], outer[3]),
        ("w-west", outer[3], outer[0]),
    ]
    walls = [
        Wall(
            id=wid,
            storey_id="s1",
            start=start,
            end=end,
            thickness=wall_thickness,
            height=wall_height,
        )
        for wid, start, end in wall_defs
    ]

    # Interior = inward offset by half the wall thickness.
    from .geometry import offset_polygon

    interior = offset_polygon(outer, distance=wall_thickness / 2)

    room = {
        "id": "r-living",
        "storey_id": "s1",
        "name": "Living",
        "number": "1.1",
        "polygon": interior,
    }

    slab = Slab(
        id="slab-1",
        storey_id="s1",
        polygon=interior,
        thickness=slab_thickness,
        offset=0.0,
    )

    roof = Roof(
        id="roof-1",
        storey_id="s1",
        polygon=outer,
        thickness=0.3,
        offset=0.0,
    )

    from .schema import Room

    storey = Storey(
        id="s1",
        name="Ground",
        z=0.0,
        walls=walls,
        openings=[],
        rooms=[Room(**room)],
        slabs=[slab],
        roofs=[roof],
    )

    return Project(id=project_id, name=name, storeys=[storey])


def add_opening(project: Project, opening: Opening) -> Project:
    """Attach a door/window to a wall. Mutates and returns the project."""
    for storey in project.storeys:
        for wall in storey.walls:
            if wall.id == opening.wall_id:
                storey.openings.append(opening)
                return project
    raise KeyError(f"wall {opening.wall_id!r} not found")
