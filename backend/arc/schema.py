"""Parametric domain schema — the single source of truth.

Everything derived (meshes, IFC, reports, 2D plan, 3D preview) comes from these
typed, JSON-able models. The LLM never writes coordinates directly; it mutates
this schema through narrow tools and the engine re-resolves geometry.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Vec2(BaseModel):
    """2D point in a storey's local coordinate system (metres)."""

    x: float
    y: float


class Vec3(BaseModel):
    x: float
    y: float
    z: float


class OpeningKind(str, Enum):
    door = "door"
    window = "window"


class Wall(BaseModel):
    """A wall segment: centerline (start, end), thickness, height."""

    id: str
    storey_id: str
    start: Vec2
    end: Vec2
    thickness: float = Field(default=0.2, gt=0)
    height: float = Field(default=2.4, gt=0)


class Opening(BaseModel):
    """Door/window hosted on a wall. Carries semantic clear dimensions.

    ``position`` is the distance along the wall centerline (from ``start``) to
    the opening's centerline. No cut geometry is stored — the engine derives it.
    """

    id: str
    wall_id: str
    kind: OpeningKind
    position: float = Field(ge=0)
    clear_width: float = Field(gt=0)
    clear_height: float = Field(gt=0)
    sill_height: float = Field(default=0.0, ge=0)


class Room(BaseModel):
    """Closed polygon + name/number + optional area constraint + adjacency."""

    id: str
    storey_id: str
    name: str
    number: str = ""
    polygon: list[Vec2] = Field(min_length=3)
    area_target: float | None = None
    adjacent_to: list[str] = []


class Slab(BaseModel):
    id: str
    storey_id: str
    polygon: list[Vec2] = Field(min_length=3)
    thickness: float = Field(default=0.3, gt=0)
    offset: float = Field(default=0.0)


class RoofKind(str, Enum):
    flat = "flat"
    gable = "gable"


class Roof(BaseModel):
    id: str
    storey_id: str
    kind: RoofKind = RoofKind.flat
    polygon: list[Vec2] = Field(min_length=3)
    thickness: float = Field(default=0.3, gt=0)
    offset: float = Field(default=0.0)
    slope: float = Field(default=0.0, ge=0)


class Storey(BaseModel):
    """Local coordinate system + z (metres above project datum)."""

    id: str
    name: str
    z: float = 0.0
    walls: list[Wall] = []
    openings: list[Opening] = []
    rooms: list[Room] = []
    slabs: list[Slab] = []
    roofs: list[Roof] = []


class Project(BaseModel):
    """Root schema object."""

    id: str
    name: str
    storeys: list[Storey] = []
    version: Literal["0.1"] = "0.1"
