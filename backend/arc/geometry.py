"""Deterministic geometry rules.

Pure functions over the schema. No side effects, no LLM, no I/O. These are the
"the model IS the code" guarantees: every measurement the engine reports is
computed here from coordinates the engine owns.
"""

from __future__ import annotations

from .schema import Project, Storey, Vec2, Wall


def _v(v: Vec2) -> tuple[float, float]:
    return (v.x, v.y)


def wall_length(wall: Wall) -> float:
    """Centerline length of a wall segment."""
    dx = wall.end.x - wall.start.x
    dy = wall.end.y - wall.start.y
    return (dx * dx + dy * dy) ** 0.5


def polygon_area(points: list[Vec2]) -> float:
    """Shoelace area of a closed polygon (absolute value)."""
    n = len(points)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        a = points[i]
        b = points[(i + 1) % n]
        s += a.x * b.y - b.x * a.y
    return abs(s) / 2.0


def shared_edge(room_a_polygon: list[Vec2], room_b_polygon: list[Vec2]) -> bool:
    """True if two room polygons share an edge (adjacency by shared edge)."""
    a_edges = {
        frozenset((_v(room_a_polygon[i]), _v(room_a_polygon[(i + 1) % len(room_a_polygon)])))
        for i in range(len(room_a_polygon))
    }
    b_edges = {
        frozenset((_v(room_b_polygon[i]), _v(room_b_polygon[(i + 1) % len(room_b_polygon)])))
        for i in range(len(room_b_polygon))
    }
    return bool(a_edges & b_edges)


def offset_polygon(points: list[Vec2], distance: float) -> list[Vec2]:
    """Offset a polygon's edges inward (positive) or outward (negative).

    Simple convex-only implementation: shift each edge by ``distance`` along its
    inward normal and intersect consecutive lines. Adequate for the box-house
    vertical slice; a robust (non-convex) offsetter is deferred.
    """
    n = len(points)
    if n < 3:
        return points
    lines: list[tuple[Vec2, Vec2]] = []
    for i in range(n):
        a = points[i]
        b = points[(i + 1) % n]
        dx = b.x - a.x
        dy = b.y - a.y
        length = (dx * dx + dy * dy) ** 0.5
        # Unit normal of the directed edge (a -> b), rotated -90 deg.
        nx = -dy / length
        ny = dx / length
        # ``distance`` is positive inward for a CCW polygon; for a CW polygon the
        # inward normal is the opposite. We detect orientation via signed area.
        # For convex, inward = cross(edge, centroid) direction; the -90deg normal
        # already points inward for CCW. Handle CW by negating below.
        lines.append((Vec2(x=a.x + nx * distance, y=a.y + ny * distance),
                      Vec2(x=b.x + nx * distance, y=b.y + ny * distance)))

    # Determine orientation so the normal points inward.
    signed = 0.0
    for i in range(n):
        a = points[i]
        b = points[(i + 1) % n]
        signed += a.x * b.y - b.x * a.y
    if signed > 0:  # CCW -> the -90deg normal points inward already
        pass
    else:  # CW -> recompute with +90deg normal
        lines = []
        for i in range(n):
            a = points[i]
            b = points[(i + 1) % n]
            dx = b.x - a.x
            dy = b.y - a.y
            length = (dx * dx + dy * dy) ** 0.5
            nx = dy / length
            ny = -dx / length
            lines.append((Vec2(x=a.x + nx * distance, y=a.y + ny * distance),
                          Vec2(x=b.x + nx * distance, y=b.y + ny * distance)))

    out: list[Vec2] = []
    for i in range(n):
        p1, p2 = lines[i]
        q1, q2 = lines[(i + 1) % n]
        out.append(_line_intersection(p1, p2, q1, q2))
    return out


def _line_intersection(a: Vec2, b: Vec2, c: Vec2, d: Vec2) -> Vec2:
    """Intersection of two infinite lines defined by point pairs."""
    r = Vec2(x=b.x - a.x, y=b.y - a.y)
    s = Vec2(x=d.x - c.x, y=d.y - c.y)
    denom = r.x * s.y - r.y * s.x
    if denom == 0:
        return b  # parallel/coincident: fall back to shared endpoint
    t = ((c.x - a.x) * s.y - (c.y - a.y) * s.x) / denom
    return Vec2(x=a.x + t * r.x, y=a.y + t * r.y)


def trim_corners(walls: list[Wall]) -> list[Wall]:
    """Placeholder for corner trimming of wall centerlines.

    For the box house, walls meet end-to-end exactly, so no trimming is required.
    Real buildings introduce T-junctions and overlaps; this is the extension
    point for the deterministic trim/join rule.
    """
    return walls


def facts(project: Project) -> dict:
    """Derive human/LLM-facing model facts from the schema.

    These are the golden-test targets: every number is computed, not stored.
    """
    n_walls = 0
    n_openings = 0
    n_rooms = 0
    n_slabs = 0
    n_roofs = 0
    total_wall_length = 0.0
    total_floor_area = 0.0
    room_areas: dict[str, float] = {}

    for storey in project.storeys:
        n_walls += len(storey.walls)
        n_openings += len(storey.openings)
        n_rooms += len(storey.rooms)
        n_slabs += len(storey.slabs)
        n_roofs += len(storey.roofs)
        for wall in storey.walls:
            total_wall_length += wall_length(wall)
        for room in storey.rooms:
            area = polygon_area(room.polygon)
            room_areas[room.id] = area
        for slab in storey.slabs:
            total_floor_area += polygon_area(slab.polygon)

    return {
        "storeys": len(project.storeys),
        "walls": n_walls,
        "openings": n_openings,
        "rooms": n_rooms,
        "slabs": n_slabs,
        "roofs": n_roofs,
        "total_wall_length": total_wall_length,
        "total_floor_area": total_floor_area,
        "room_areas": room_areas,
    }
