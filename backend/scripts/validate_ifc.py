"""Optional independent validation of an Arc IFC4 file with IfcOpenShell.

Not needed at runtime (Arc's writer owns its STEP text). Run with any Python
that has ``ifcopenshell`` installed, from ``backend/``::

    python scripts\\validate_ifc.py ..\\frontend\\public\\samples\\arc-box-house.ifc
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = Path(sys.argv[1]).resolve()
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.shape
    from ifcopenshell.validate import json_logger, validate

    model = ifcopenshell.open(str(path))
    logger = json_logger()
    validate(model, logger=logger, express_rules=True)
    errors = [
        {
            "message": getattr(s, "message", str(s)),
            "level": getattr(s, "level", None),
        }
        for s in logger.statements
    ]

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    geometry: list[dict] = []
    for product in model.by_type("IfcWall") + model.by_type("IfcSlab") + model.by_type("IfcDoor") + model.by_type("IfcWindow"):
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            volume = ifcopenshell.util.shape.get_volume(shape.geometry)
            geometry.append(
                {
                    "type": product.is_a(),
                    "name": product.Name,
                    "volume_m3": round(volume, 4),
                    "vertices": len(shape.geometry.verts) // 3,
                }
            )
        except Exception as exc:  # pragma: no cover - diagnostic path
            geometry.append(
                {"type": product.is_a(), "name": product.Name, "error": str(exc)}
            )

    result = {
        "file": str(path),
        "schema": model.schema,
        "entities": len(list(model)),
        "express_errors": errors,
        "counts": {
            "walls": len(model.by_type("IfcWall")),
            "slabs": len(model.by_type("IfcSlab")),
            "doors": len(model.by_type("IfcDoor")),
            "windows": len(model.by_type("IfcWindow")),
            "spaces": len(model.by_type("IfcSpace")),
            "openings": len(model.by_type("IfcOpeningElement")),
            "voids": len(model.by_type("IfcRelVoidsElement")),
            "fills": len(model.by_type("IfcRelFillsElement")),
        },
        "geometry": geometry,
    }
    print(json.dumps(result, indent=2))
    return 0 if not errors and all("error" not in g for g in geometry) else 1


if __name__ == "__main__":
    raise SystemExit(main())
