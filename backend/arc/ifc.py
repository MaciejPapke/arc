"""IFC4 adapter: Arc schema -> STEP text -> Arc schema.

IFC is an exchange format derived from Arc's parametric schema, never the
source of truth. The writer emits a standards-shaped IFC4 file with explicit
geometry (extruded solids, real opening voids, fills) plus small ``Arc_PSet_*``
property sets that carry the parametric intent IFC cannot express itself.

The reader reconstructs the same ``Project`` from that file. For third-party
IFCs we only inspect the STEP graph (schema, entity counts, storeys); the
browser viewer renders arbitrary IFC via web-ifc.
"""

from __future__ import annotations

import json
import math
from typing import Any

from .schema import (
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
from .step import (
    STAR,
    Entity,
    Enum,
    Ref,
    StepFile,
    StepWriter,
    Typed,
    deterministic_guid,
    fmt_string,
    iter_refs,
    parse_step,
)

# A fixed timestamp keeps golden files and deterministic GUIDs stable.
FIXED_TIMESTAMP = "2026-01-01T00:00:00"
FIXED_TIMESTAMP_EPOCH = 1767225600

# Property set names (Arc's own, legal IFC property sets).
PSET_PROJECT = "Arc_PSet_Project"
PSET_STOREY = "Arc_PSet_Storey"
PSET_WALL = "Arc_PSet_Wall"
PSET_OPENING = "Arc_PSet_Opening"
PSET_ROOM = "Arc_PSet_Room"
PSET_SLAB = "Arc_PSet_Slab"
PSET_ROOF = "Arc_PSet_Roof"


def _bool_enum(value: bool) -> Enum:
    return Enum("T" if value else "F")


class _IfcWriter:
    def __init__(self, project: Project, filename: str | None = None) -> None:
        self.project = project
        self.filename = filename or f"{project.id}.ifc"
        self.step = StepWriter()
        self._guid_counter = 0
        self._psets_for: list[tuple[Ref, str, dict[str, tuple[str, Any]]]] = []
        self._voids_for: list[tuple[Ref, Ref]] = []
        self._fills_for: list[tuple[Ref, Ref]] = []
        self._contained: dict[str, list[Ref]] = {}
        self._spaces: dict[str, list[Ref]] = {}
        self._wall_placements: dict[str, Ref] = {}
        self._owner: Ref = None  # type: ignore[assignment]
        self._model_ctx: Ref = None  # type: ignore[assignment]
        self._body_ctx: Ref = None  # type: ignore[assignment]
        self._root_placement: Ref = None  # type: ignore[assignment]

    # -- low-level STEP builders -------------------------------------------
    def _guid(self, *parts: str) -> str:
        self._guid_counter += 1
        return deterministic_guid(self.project.id, str(self._guid_counter), *parts)

    def _point(self, x: float, y: float, z: float | None = None) -> Ref:
        coords: tuple[float, ...] = (float(x), float(y)) if z is None else (
            float(x),
            float(y),
            float(z),
        )
        return self.step.add("IFCCARTESIANPOINT", coords)

    def _direction(self, x: float, y: float, z: float | None = None) -> Ref:
        ratios: tuple[float, ...] = (float(x), float(y)) if z is None else (
            float(x),
            float(y),
            float(z),
        )
        return self.step.add("IFCDIRECTION", ratios)

    def _axis2d(self, x: float, y: float, ref_x: float = 1.0, ref_y: float = 0.0) -> Ref:
        return self.step.add(
            "IFCAXIS2PLACEMENT2D",
            self._point(x, y),
            self._direction(ref_x, ref_y),
        )

    def _axis3d(
        self,
        origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
        ref_x: tuple[float, float, float] = (1.0, 0.0, 0.0),
        axis: tuple[float, float, float] = (0.0, 0.0, 1.0),
    ) -> Ref:
        return self.step.add(
            "IFCAXIS2PLACEMENT3D",
            self._point(*origin),
            self._direction(*axis),
            self._direction(*ref_x),
        )

    def _local_placement(self, rel_to: Ref | None, relative: Ref) -> Ref:
        return self.step.add("IFCLOCALPLACEMENT", rel_to, relative)

    def _rect_profile(
        self, center_x: float, center_y: float, xdim: float, ydim: float
    ) -> Ref:
        position = self._axis2d(center_x, center_y)
        return self.step.add(
            "IFCRECTANGLEPROFILEDEF",
            Enum("AREA"),
            None,
            position,
            float(xdim),
            float(ydim),
        )

    def _poly_profile(self, polygon: list[Vec2]) -> Ref:
        if len(polygon) < 3:
            raise ValueError("a profile polygon needs at least 3 points")
        pts = [self._point(p.x, p.y) for p in polygon]
        pts.append(pts[0])  # closed polyline
        curve = self.step.add("IFCPOLYLINE", pts)
        return self.step.add("IFCARBITRARYCLOSEDPROFILEDEF", Enum("AREA"), None, curve)

    def _extruded(self, profile: Ref, depth: float) -> Ref:
        if depth <= 0:
            raise ValueError("extrusion depth must be positive")
        position = self._axis3d()
        direction = self._direction(0.0, 0.0, 1.0)
        return self.step.add(
            "IFCEXTRUDEDAREASOLID", profile, position, direction, float(depth)
        )

    def _shape(
        self,
        solid: Ref,
        *,
        axis_curve: Ref | None = None,
    ) -> Ref:
        reps: list[Ref] = [
            self.step.add(
                "IFCSHAPEREPRESENTATION",
                self._body_ctx,
                "Body",
                "SweptSolid",
                [solid],
            )
        ]
        if axis_curve is not None:
            reps.append(
                self.step.add(
                    "IFCSHAPEREPRESENTATION",
                    self._model_ctx,
                    "Axis",
                    "Curve2D",
                    [axis_curve],
                )
            )
        return self.step.add("IFCPRODUCTDEFINITIONSHAPE", None, None, reps)

    def _attach_pset(
        self, product: Ref, name: str, props: dict[str, tuple[str, Any]]
    ) -> None:
        self._psets_for.append((product, name, props))

    # -- header entities ----------------------------------------------------
    def _setup_owner_and_context(self) -> None:
        person = self.step.add(
            "IFCPERSON", None, None, "Arc", None, None, None, None, None
        )
        org = self.step.add(
            "IFCORGANIZATION", None, "Arc", None, None, None
        )
        pno = self.step.add("IFCPERSONANDORGANIZATION", person, org, None)
        app = self.step.add(
            "IFCAPPLICATION", org, "0.1.0", "Arc IFC4 writer", "ARC"
        )
        self._owner = self.step.add(
            "IFCOWNERHISTORY",
            pno,
            app,
            None,
            Enum("ADDED"),
            FIXED_TIMESTAMP_EPOCH,
            pno,
            app,
            FIXED_TIMESTAMP_EPOCH,
        )

        wcs = self._axis3d()
        self._model_ctx = self.step.add(
            "IFCGEOMETRICREPRESENTATIONCONTEXT",
            None,
            "Model",
            3,
            1e-5,
            wcs,
            None,
        )
        self._body_ctx = self.step.add(
            "IFCGEOMETRICREPRESENTATIONSUBCONTEXT",
            "Body",
            "Model",
            STAR,
            STAR,
            STAR,
            STAR,
            self._model_ctx,
            None,
            Enum("MODEL_VIEW"),
            None,
        )
        self._root_placement = self._local_placement(None, self._axis3d())

        units = [
            self.step.add(
                "IFCSIUNIT", STAR, Enum("LENGTHUNIT"), None, Enum("METRE")
            ),
            self.step.add(
                "IFCSIUNIT", STAR, Enum("AREAUNIT"), None, Enum("SQUARE_METRE")
            ),
            self.step.add(
                "IFCSIUNIT", STAR, Enum("VOLUMEUNIT"), None, Enum("CUBIC_METRE")
            ),
            self.step.add(
                "IFCSIUNIT", STAR, Enum("PLANEANGLEUNIT"), None, Enum("RADIAN")
            ),
        ]
        unit_assignment = self.step.add("IFCUNITASSIGNMENT", units)

        project = self.step.add(
            "IFCPROJECT",
            self._guid("project"),
            self._owner,
            self.project.name,
            None,
            None,
            None,
            None,
            [self._model_ctx],
            unit_assignment,
        )
        self._attach_pset(
            project,
            PSET_PROJECT,
            {
                "ProjectId": ("label", self.project.id),
                "SchemaVersion": ("label", self.project.version),
            },
        )

        site = self.step.add(
            "IFCSITE",
            self._guid("site"),
            self._owner,
            "Site",
            None,
            None,
            self._local_placement(self._root_placement, self._axis3d()),
            None,
            None,
            Enum("ELEMENT"),
            None,
            None,
            None,
            None,
            None,
        )
        building_placement = self._local_placement(None, self._axis3d())
        building = self.step.add(
            "IFCBUILDING",
            self._guid("building"),
            self._owner,
            "Building",
            None,
            None,
            building_placement,
            None,
            None,
            Enum("ELEMENT"),
            None,
            None,
            None,
        )
        self._project = project
        self._site = site
        self._building = building
        self._building_placement = building_placement
        self._storeys: list[tuple[Storey, Ref, Ref]] = []

    def _add_storey(self, storey: Storey) -> tuple[Ref, Ref]:
        placement = self._local_placement(
            self._building_placement,
            self._axis3d(origin=(0.0, 0.0, storey.z)),
        )
        ent = self.step.add(
            "IFCBUILDINGSTOREY",
            self._guid("storey", storey.id),
            self._owner,
            storey.name,
            None,
            None,
            placement,
            None,
            None,
            Enum("ELEMENT"),
            float(storey.z),
        )
        self._attach_pset(ent, PSET_STOREY, {"ArcId": ("label", storey.id)})
        self._contained[storey.id] = []
        self._spaces[storey.id] = []
        self._storeys.append((storey, ent, placement))
        return ent, placement

    # -- products ------------------------------------------------------------
    def _add_wall(
        self,
        wall: Wall,
        storey_placement: Ref,
        storey_id: str,
    ) -> Ref:
        dx = wall.end.x - wall.start.x
        dy = wall.end.y - wall.start.y
        length = math.hypot(dx, dy)
        if length <= 0:
            raise ValueError(f"wall {wall.id!r} has zero length")
        theta = math.atan2(dy, dx)

        profile = self._rect_profile(length / 2.0, 0.0, length, wall.thickness)
        solid = self._extruded(profile, wall.height)
        axis_curve = self.step.add(
            "IFCPOLYLINE",
            [self._point(0.0, 0.0), self._point(length, 0.0)],
        )
        shape = self._shape(solid, axis_curve=axis_curve)
        placement = self._local_placement(
            storey_placement,
            self._axis3d(
                origin=(wall.start.x, wall.start.y, 0.0),
                ref_x=(math.cos(theta), math.sin(theta), 0.0),
            ),
        )
        ent = self.step.add(
            "IFCWALL",
            self._guid("wall", wall.id),
            self._owner,
            wall.id,
            None,
            None,
            placement,
            shape,
            wall.id,
            Enum("SOLIDWALL"),
        )
        self._attach_pset(
            ent,
            PSET_WALL,
            {
                "ArcId": ("label", wall.id),
                "StartX": ("real", wall.start.x),
                "StartY": ("real", wall.start.y),
                "EndX": ("real", wall.end.x),
                "EndY": ("real", wall.end.y),
                "Thickness": ("real", wall.thickness),
                "Height": ("real", wall.height),
            },
        )
        self._contained[storey_id].append(ent)
        self._wall_placements[wall.id] = placement
        return ent

    def _add_opening(
        self,
        opening: Opening,
        wall: Wall,
        wall_ref: Ref,
        wall_placement: Ref,
        storey_id: str,
    ) -> None:
        is_door = opening.kind == OpeningKind.door
        sill = 0.0 if is_door else opening.sill_height

        # The void element: a box slightly deeper than the wall, centered on
        # the wall axis, spanning the opening's clear width/height.
        void_depth_y = wall.thickness + 0.04
        void_profile = self._rect_profile(0.0, 0.0, opening.clear_width, void_depth_y)
        void_solid = self._extruded(void_profile, opening.clear_height)
        void_shape = self._shape(void_solid)
        void_placement = self._local_placement(
            wall_placement,
            self._axis3d(origin=(opening.position, 0.0, sill)),
        )
        void = self.step.add(
            "IFCOPENINGELEMENT",
            self._guid("opening", opening.id),
            self._owner,
            f"{opening.id}-void",
            None,
            None,
            void_placement,
            void_shape,
            None,
            Enum("OPENING"),
        )
        self._voids_for.append((wall_ref, void))

        # The filling element: door panel or window glass inside the void.
        if is_door:
            panel_thickness = wall.thickness * 0.6
        else:
            panel_thickness = max(wall.thickness - 0.04, wall.thickness * 0.2)
        fill_profile = self._rect_profile(
            0.0, 0.0, opening.clear_width, panel_thickness
        )
        fill_solid = self._extruded(fill_profile, opening.clear_height)
        fill_shape = self._shape(fill_solid)
        fill_placement = self._local_placement(
            wall_placement,
            self._axis3d(origin=(opening.position, 0.0, sill)),
        )
        fill_class = "IFCDOOR" if is_door else "IFCWINDOW"
        if is_door:
            fill = self.step.add(
                fill_class,
                self._guid("door", opening.id),
                self._owner,
                opening.id,
                None,
                None,
                fill_placement,
                fill_shape,
                opening.id,
                float(opening.clear_height),
                float(opening.clear_width),
                Enum("DOOR"),
                Enum("NOTDEFINED"),
                None,
            )
        else:
            fill = self.step.add(
                fill_class,
                self._guid("window", opening.id),
                self._owner,
                opening.id,
                None,
                None,
                fill_placement,
                fill_shape,
                opening.id,
                float(opening.clear_height),
                float(opening.clear_width),
                Enum("WINDOW"),
                Enum("SINGLE_PANEL"),
                None,
            )
        self._fills_for.append((void, fill))
        self._attach_pset(
            fill,
            PSET_OPENING,
            {
                "ArcId": ("label", opening.id),
                "WallId": ("label", opening.wall_id),
                "Kind": ("label", opening.kind.value),
                "Position": ("real", opening.position),
                "ClearWidth": ("real", opening.clear_width),
                "ClearHeight": ("real", opening.clear_height),
                "SillHeight": ("real", opening.sill_height),
            },
        )
        self._contained[storey_id].append(fill)

    def _add_room(
        self, room: Room, storey_placement: Ref, storey_id: str, height: float
    ) -> Ref:
        profile = self._poly_profile(room.polygon)
        solid = self._extruded(profile, height)
        shape = self._shape(solid)
        placement = self._local_placement(
            storey_placement,
            self._axis3d(origin=(0.0, 0.0, 0.0)),
        )
        ent = self.step.add(
            "IFCSPACE",
            self._guid("space", room.id),
            self._owner,
            room.id,
            None,
            None,
            placement,
            shape,
            room.name,
            Enum("ELEMENT"),
            Enum("SPACE"),
            0.0,
        )
        props: dict[str, tuple[str, Any]] = {
            "ArcId": ("label", room.id),
            "Number": ("label", room.number),
            "AdjacentTo": ("text", json.dumps(room.adjacent_to)),
        }
        if room.area_target is not None:
            props["AreaTarget"] = ("real", room.area_target)
        self._attach_pset(ent, PSET_ROOM, props)
        self._spaces[storey_id].append(ent)
        return ent

    def _add_slab(
        self, slab: Slab, storey_placement: Ref, storey_id: str
    ) -> Ref:
        profile = self._poly_profile(slab.polygon)
        solid = self._extruded(profile, slab.thickness)
        shape = self._shape(solid)
        placement = self._local_placement(
            storey_placement,
            self._axis3d(origin=(0.0, 0.0, slab.offset - slab.thickness)),
        )
        ent = self.step.add(
            "IFCSLAB",
            self._guid("slab", slab.id),
            self._owner,
            slab.id,
            None,
            None,
            placement,
            shape,
            slab.id,
            Enum("BASESLAB"),
        )
        self._attach_pset(
            ent,
            PSET_SLAB,
            {"ArcId": ("label", slab.id), "Offset": ("real", slab.offset)},
        )
        self._contained[storey_id].append(ent)
        return ent

    def _add_roof(
        self, roof: Roof, storey_placement: Ref, storey_id: str, wall_top: float
    ) -> Ref:
        profile = self._poly_profile(roof.polygon)
        solid = self._extruded(profile, roof.thickness)
        shape = self._shape(solid)
        placement = self._local_placement(
            storey_placement,
            self._axis3d(origin=(0.0, 0.0, wall_top + roof.offset)),
        )
        ent = self.step.add(
            "IFCSLAB",
            self._guid("roof", roof.id),
            self._owner,
            roof.id,
            None,
            None,
            placement,
            shape,
            roof.id,
            Enum("ROOF"),
        )
        self._attach_pset(
            ent,
            PSET_ROOF,
            {
                "ArcId": ("label", roof.id),
                "Kind": ("label", roof.kind.value),
                "Offset": ("real", roof.offset),
                "Slope": ("real", roof.slope),
            },
        )
        self._contained[storey_id].append(ent)
        return ent

    # -- relationships & psets ----------------------------------------------
    def _relate(self, kind: str, args: list[Any], *guid_parts: str) -> Ref:
        return self.step.add(
            kind,
            self._guid("rel", kind, *guid_parts),
            self._owner,
            None,
            None,
            *args,
        )

    def _emit_psets(self) -> None:
        for index, (product, name, props) in enumerate(self._psets_for):
            prop_refs: list[Ref] = []
            for prop_name, (kind, value) in sorted(props.items()):
                nominal: Any
                if kind == "label":
                    nominal = Typed("IFCLABEL", (str(value),))
                elif kind == "text":
                    nominal = Typed("IFCTEXT", (str(value),))
                elif kind == "real":
                    nominal = Typed("IFCREAL", (float(value),))
                elif kind == "integer":
                    nominal = Typed("IFCINTEGER", (int(value),))
                elif kind == "boolean":
                    nominal = Typed("IFCBOOLEAN", (_bool_enum(bool(value)),))
                elif kind == "identifier":
                    nominal = Typed("IFCIDENTIFIER", (str(value),))
                else:  # pragma: no cover - guarded by callers
                    raise ValueError(f"unknown pset value kind {kind!r}")
                prop = self.step.add(
                    "IFCPROPERTYSINGLEVALUE", prop_name, None, nominal, None
                )
                prop_refs.append(prop)
            pset = self.step.add(
                "IFCPROPERTYSET",
                self._guid("pset", str(index), name),
                self._owner,
                name,
                None,
                prop_refs,
            )
            self._relate(
                "IFCRELDEFINESBYPROPERTIES",
                [[product], pset],
                str(index),
            )

    def build(self) -> str:
        self._setup_owner_and_context()
        storey_refs: list[Ref] = []
        self._wall_refs: dict[str, Ref] = {}
        for storey in self.project.storeys:
            storey_ent, storey_placement = self._add_storey(storey)
            storey_refs.append(storey_ent)

            for wall in storey.walls:
                wall_ref = self._add_wall(wall, storey_placement, storey.id)
                self._wall_refs[wall.id] = wall_ref
            walls_by_id = {w.id: w for w in storey.walls}
            for opening in storey.openings:
                wall = walls_by_id.get(opening.wall_id)
                if wall is None:
                    raise KeyError(
                        f"opening {opening.id!r} references missing wall {opening.wall_id!r}"
                    )
                wall_ref = self._wall_refs[wall.id]
                self._add_opening(
                    opening,
                    wall,
                    wall_ref,
                    self._wall_placements[wall.id],
                    storey.id,
                )

            wall_top = max((w.height for w in storey.walls), default=2.4)
            for room in storey.rooms:
                self._add_room(room, storey_placement, storey.id, wall_top)
            for slab in storey.slabs:
                self._add_slab(slab, storey_placement, storey.id)
            for roof in storey.roofs:
                self._add_roof(roof, storey_placement, storey.id, wall_top)

            if self._spaces[storey.id]:
                self._relate(
                    "IFCRELAGGREGATES",
                    [storey_ent, self._spaces[storey.id]],
                    "spaces",
                    storey.id,
                )

        # Project -> site -> building -> storeys aggregation.
        self._relate("IFCRELAGGREGATES", [self._project, [self._site]], "site")
        self._relate(
            "IFCRELAGGREGATES", [self._site, [self._building]], "building"
        )
        if storey_refs:
            self._relate(
                "IFCRELAGGREGATES", [self._building, storey_refs], "storeys"
            )

        # Elements contained in their storeys.
        for storey, storey_ref, _placement in self._storeys:
            elements = self._contained[storey.id]
            if not elements:
                continue
            self._relate(
                "IFCRELCONTAINEDINSPATIALSTRUCTURE",
                [elements, storey_ref],
                "contained",
                storey.id,
            )

        for index, (wall_ref, void_ref) in enumerate(self._voids_for):
            self._relate(
                "IFCRELVOIDSELEMENT",
                [wall_ref, void_ref],
                "void",
                str(index),
            )
        for index, (void_ref, fill_ref) in enumerate(self._fills_for):
            self._relate(
                "IFCRELFILLSELEMENT",
                [void_ref, fill_ref],
                "fill",
                str(index),
            )

        self._emit_psets()
        return self.step.text(filename=self.filename)


def export_ifc(project: Project, *, filename: str | None = None) -> str:
    """Serialise an Arc ``Project`` as an IFC4 STEP Physical File."""
    return _IfcWriter(project, filename).build()


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------


def _pset_index(step: StepFile) -> dict[int, dict[str, dict[str, Any]]]:
    """Map product entity id -> {pset name -> {property name -> value}}."""
    result: dict[int, dict[str, dict[str, Any]]] = {}
    for rel in step.of_type("IFCRELDEFINESBYPROPERTIES"):
        related = rel.args[4]
        pset_ref = rel.args[5]
        pset = step.get(pset_ref) if isinstance(pset_ref, Ref) else None
        if pset is None or pset.type != "IFCPROPERTYSET":
            continue
        pset_name = pset.args[2]
        props: dict[str, Any] = {}
        for prop_ref in pset.args[4] or []:
            prop = step.get(prop_ref)
            if prop is None or prop.type != "IFCPROPERTYSINGLEVALUE":
                continue
            name = prop.args[0]
            nominal = prop.args[2]
            if isinstance(nominal, Typed):
                kind = nominal.name.upper()
                val = nominal.args[0] if nominal.args else None
                if kind in ("IFCBOOLEAN", "IFCLOGICAL"):
                    val = val.name == "T" if isinstance(val, Enum) else bool(val)
                elif kind in ("IFCINTEGER", "IFCCOUNTMEASURE"):
                    val = int(val)
                elif kind in (
                    "IFCREAL",
                    "IFCLENGTHMEASURE",
                    "IFCAREAMEASURE",
                    "IFCPOSITIVELENGTHMEASURE",
                    "IFCNUMERICMEASURE",
                ):
                    val = float(val)
                elif kind in (
                    "IFCLABEL",
                    "IFCTEXT",
                    "IFCIDENTIFIER",
                    "IFCDESCRIPTIVE",
                ):
                    val = str(val)
                props[str(name)] = val
        for target in related or []:
            if isinstance(target, Ref):
                result.setdefault(target.id, {})[str(pset_name)] = props
    return result


def _pset(
    psets: dict[int, dict[str, dict[str, Any]]], entity: Entity, name: str
) -> dict[str, Any] | None:
    return psets.get(entity.id, {}).get(name)


def _ref_id(value: Any) -> int | None:
    return value.id if isinstance(value, Ref) else None


def _aggregated_children(
    step: StepFile, parent_id: int, *, relation: str = "IFCRELAGGREGATES"
) -> list[Ref]:
    children: list[Ref] = []
    for rel in step.of_type(relation):
        if relation == "IFCRELAGGREGATES":
            relating, related = rel.args[4], rel.args[5]
        else:
            raise ValueError(relation)
        if _ref_id(relating) == parent_id and isinstance(related, list):
            children.extend(r for r in related if isinstance(r, Ref))
    return children


def _body_geometry(
    step: StepFile, product: Entity
) -> tuple[list[Vec2], float]:
    """Extract (polygon, extrusion depth) from a product's Body SweptSolid."""
    rep_ref = product.args[6]
    rep = step.get(rep_ref) if isinstance(rep_ref, Ref) else None
    if rep is None or rep.type != "IFCPRODUCTDEFINITIONSHAPE":
        raise ValueError(f"product #{product.id} ({product.type}) has no shape")
    for shape_ref in rep.args[2] or []:
        shape = step.get(shape_ref)
        if shape is None or shape.type != "IFCSHAPEREPRESENTATION":
            continue
        if shape.args[1] != "Body":
            continue
        for item_ref in shape.args[3] or []:
            item = step.get(item_ref)
            if item is None:
                continue
            if item.type != "IFCEXTRUDEDAREASOLID":
                raise ValueError(
                    f"product #{product.id}: unsupported solid {item.type}"
                )
            profile = step.get(item.args[0])
            if profile is None or profile.type != "IFCARBITRARYCLOSEDPROFILEDEF":
                raise ValueError(
                    f"product #{product.id}: unsupported profile "
                    f"{profile.type if profile else None}"
                )
            curve = step.get(profile.args[2])
            if curve is None or curve.type != "IFCPOLYLINE":
                raise ValueError(
                    f"product #{product.id}: unsupported outer curve "
                    f"{curve.type if curve else None}"
                )
            points: list[Vec2] = []
            for pt_ref in curve.args[0] or []:
                pt = step.get(pt_ref)
                if pt is None or pt.type != "IFCCARTESIANPOINT":
                    raise ValueError(f"product #{product.id}: bad polyline point")
                coords = pt.args[0]
                points.append(Vec2(x=float(coords[0]), y=float(coords[1])))
            if len(points) >= 2 and points[0].x == points[-1].x and points[0].y == points[-1].y:
                points = points[:-1]
            depth = float(item.args[3])
            return points, depth
    raise ValueError(f"product #{product.id} has no Body representation")


def _require_pset(
    psets: dict[int, dict[str, dict[str, Any]]], entity: Entity, name: str
) -> dict[str, Any]:
    props = _pset(psets, entity, name)
    if props is None:
        raise ValueError(
            f"{entity.type} #{entity.id} has no {name} property set; "
            "not an Arc-authored IFC subset file"
        )
    return props


def import_ifc(text: str) -> Project:
    """Reconstruct an Arc ``Project`` from an Arc-authored IFC4 file."""
    step = parse_step(text)
    psets = _pset_index(step)

    projects = step.of_type("IFCPROJECT")
    if len(projects) != 1:
        raise ValueError(f"expected 1 IfcProject, found {len(projects)}")
    project_ent = projects[0]
    project_pset = _require_pset(psets, project_ent, PSET_PROJECT)
    project_id = str(project_pset.get("ProjectId", project_ent.args[2]))
    project_name = str(project_ent.args[2] or "")
    version = str(project_pset.get("SchemaVersion", "0.1"))
    if version != "0.1":
        raise ValueError(f"unsupported Arc schema version {version!r}")

    # Project -> site -> building -> storeys.
    site_refs = _aggregated_children(step, project_ent.id)
    storey_refs: list[Ref] = []
    if site_refs:
        building_refs = _aggregated_children(step, site_refs[0].id)
        if building_refs:
            storey_refs = _aggregated_children(step, building_refs[0].id)
    if not storey_refs:
        storey_refs = [
            Ref(e.id)
            for e in sorted(step.of_type("IFCBUILDINGSTOREY"), key=lambda e: e.id)
        ]

    # Contained elements per storey, preserving order.
    contained: dict[int, list[Ref]] = {}
    for rel in step.of_type("IFCRELCONTAINEDINSPATIALSTRUCTURE"):
        storey_id = _ref_id(rel.args[5])
        if storey_id is None:
            continue
        contained.setdefault(storey_id, []).extend(
            r for r in (rel.args[4] or []) if isinstance(r, Ref)
        )

    storeys: list[Storey] = []
    for storey_ref in storey_refs:
        storey_ent = step.get(storey_ref)
        if storey_ent is None:
            continue
        storey_pset = _pset(psets, storey_ent, PSET_STOREY) or {}
        storey_id = str(storey_pset.get("ArcId", storey_ent.args[8] or ""))
        storey_name = str(storey_ent.args[2] or "")
        z = float(storey_ent.args[9]) if storey_ent.args[9] is not None else 0.0

        walls: list[Wall] = []
        openings: list[Opening] = []
        slabs: list[Slab] = []
        roofs: list[Roof] = []

        for element_ref in contained.get(storey_ent.id, []):
            element = step.get(element_ref)
            if element is None:
                continue
            etype = element.type.upper()
            if etype in ("IFCWALL", "IFCWALLSTANDARDCASE"):
                wp = _require_pset(psets, element, PSET_WALL)
                walls.append(
                    Wall(
                        id=str(wp["ArcId"]),
                        storey_id=storey_id,
                        start=Vec2(x=float(wp["StartX"]), y=float(wp["StartY"])),
                        end=Vec2(x=float(wp["EndX"]), y=float(wp["EndY"])),
                        thickness=float(wp["Thickness"]),
                        height=float(wp["Height"]),
                    )
                )
            elif etype in ("IFCDOOR", "IFCWINDOW"):
                op = _require_pset(psets, element, PSET_OPENING)
                kind = str(op.get("Kind"))
                if kind not in ("door", "window"):
                    kind = "door" if etype == "IFCDOOR" else "window"
                openings.append(
                    Opening(
                        id=str(op["ArcId"]),
                        wall_id=str(op["WallId"]),
                        kind=OpeningKind(kind),
                        position=float(op["Position"]),
                        clear_width=float(op["ClearWidth"]),
                        clear_height=float(op["ClearHeight"]),
                        sill_height=float(op["SillHeight"]),
                    )
                )
            elif etype == "IFCSLAB":
                roof_pset = _pset(psets, element, PSET_ROOF)
                polygon, thickness = _body_geometry(step, element)
                if roof_pset is not None:
                    roofs.append(
                        Roof(
                            id=str(roof_pset["ArcId"]),
                            storey_id=storey_id,
                            kind=RoofKind(str(roof_pset["Kind"])),
                            polygon=polygon,
                            thickness=thickness,
                            offset=float(roof_pset["Offset"]),
                            slope=float(roof_pset["Slope"]),
                        )
                    )
                else:
                    slab_pset = _require_pset(psets, element, PSET_SLAB)
                    slabs.append(
                        Slab(
                            id=str(slab_pset["ArcId"]),
                            storey_id=storey_id,
                            polygon=polygon,
                            thickness=thickness,
                            offset=float(slab_pset["Offset"]),
                        )
                    )

        # IfcSpace (rooms) are aggregated under the storey as spatial children.
        rooms: list[Room] = []
        for space_ref in _aggregated_children(step, storey_ent.id):
            space = step.get(space_ref)
            if space is None or space.type != "IFCSPACE":
                continue
            rp = _require_pset(psets, space, PSET_ROOM)
            polygon, _depth = _body_geometry(step, space)
            adjacent_raw = str(rp.get("AdjacentTo", "[]"))
            try:
                adjacent = [str(x) for x in json.loads(adjacent_raw)]
            except json.JSONDecodeError:
                adjacent = [s for s in adjacent_raw.split(",") if s]
            rooms.append(
                Room(
                    id=str(rp["ArcId"]),
                    storey_id=storey_id,
                    name=str(space.args[7] or ""),
                    number=str(rp.get("Number", "")),
                    polygon=polygon,
                    area_target=(
                        float(rp["AreaTarget"])
                        if rp.get("AreaTarget") is not None
                        else None
                    ),
                    adjacent_to=adjacent,
                )
            )

        storeys.append(
            Storey(
                id=storey_id,
                name=storey_name,
                z=z,
                walls=walls,
                openings=openings,
                rooms=rooms,
                slabs=slabs,
                roofs=roofs,
            )
        )

    return Project(
        id=project_id,
        name=project_name,
        storeys=storeys,
        version="0.1",
    )


# ---------------------------------------------------------------------------
# Inspection (any IFC STEP file, regardless of authoring tool)
# ---------------------------------------------------------------------------


def inspect_ifc(text: str) -> dict[str, Any]:
    """Summarise any IFC STEP file using only the Arc STEP parser."""
    step = parse_step(text)
    counts: dict[str, int] = {}
    for entity in step.entities.values():
        counts[entity.type] = counts.get(entity.type, 0) + 1

    def count(*types: str) -> int:
        return sum(counts.get(t, 0) for t in types)

    storey_names = [
        str(e.args[2] or f"Storey #{e.id}")
        for e in sorted(step.of_type("IFCBUILDINGSTOREY"), key=lambda e: e.id)
    ]
    return {
        "schema": step.schema,
        "entities": len(step.entities),
        "entity_counts": dict(sorted(counts.items())),
        "counts": {
            "projects": count("IFCPROJECT"),
            "sites": count("IFCSITE"),
            "buildings": count("IFCBUILDING"),
            "storeys": count("IFCBUILDINGSTOREY"),
            "walls": count("IFCWALL", "IFCWALLSTANDARDCASE", "IFCWALLELEMENTEDCASE"),
            "slabs": count("IFCSLAB"),
            "doors": count("IFCDOOR", "IFCDOORSTANDARDCASE"),
            "windows": count("IFCWINDOW", "IFCWINDOWSTANDARDCASE"),
            "spaces": count("IFCSPACE"),
            "openings": count("IFCOPENINGELEMENT", "IFCOPENINGSTANDARDCASE"),
            "voids": count("IFCRELVOIDSELEMENT"),
            "fills": count("IFCRELFILLSELEMENT"),
            "contained": count("IFCRELCONTAINEDINSPATIALSTRUCTURE"),
            "aggregates": count("IFCRELAGGREGATES"),
        },
        "storeys": storey_names,
    }
