"""Golden test: prompt -> expected model facts.

Phase A gate. A box house of known dimensions must produce exact, computed facts
from the engine — proving coordinates are owned by code, not the LLM.
"""

import pytest

from arc.engine import add_opening, box_house
from arc.geometry import facts, polygon_area, wall_length
from arc.schema import Opening, OpeningKind


def test_box_house_golden_facts():
    p = box_house(width=8.0, length=6.0, wall_thickness=0.2, wall_height=2.4)

    f = facts(p)

    assert f["storeys"] == 1
    assert f["walls"] == 4
    assert f["openings"] == 0
    assert f["rooms"] == 1
    assert f["slabs"] == 1
    assert f["roofs"] == 1

    # Perimeter wall centerline length: 2 * (8 + 6) = 28 m.
    assert f["total_wall_length"] == pytest.approx(28.0)

    # Interior area: inward offset by 0.1 each side -> 7.8 x 5.8 = 45.24 m².
    assert f["total_floor_area"] == pytest.approx((8.0 - 0.2) * (6.0 - 0.2))
    assert f["room_areas"]["r-living"] == pytest.approx(7.8 * 5.8)


def test_wall_length_and_polygon_area():
    from arc.schema import Wall, Vec2

    w = Wall(
        id="w",
        storey_id="s1",
        start=Vec2(x=0, y=0),
        end=Vec2(x=3, y=4),
    )
    assert wall_length(w) == pytest.approx(5.0)

    square = [Vec2(x=0, y=0), Vec2(x=2, y=0), Vec2(x=2, y=2), Vec2(x=0, y=2)]
    assert polygon_area(square) == pytest.approx(4.0)


def test_opening_hosts_on_wall():
    p = box_house(width=8.0, length=6.0, wall_thickness=0.2)
    p = add_opening(
        p,
        Opening(
            id="d1",
            wall_id="w-south",
            kind=OpeningKind.door,
            position=2.0,
            clear_width=1.0,
            clear_height=2.1,
        ),
    )

    assert facts(p)["openings"] == 1
    assert p.storeys[0].openings[0].wall_id == "w-south"


def test_opening_on_missing_wall_raises():
    p = box_house()
    with pytest.raises(KeyError):
        add_opening(
            p,
            Opening(
                id="x",
                wall_id="no-such-wall",
                kind=OpeningKind.door,
                position=1.0,
                clear_width=0.9,
                clear_height=2.0,
            ),
        )
