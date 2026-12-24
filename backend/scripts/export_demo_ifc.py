"""Write the Arc demo house IFC4 file served by the public viewer.

Run from ``backend/``::

    .venv\\Scripts\\python.exe scripts\\export_demo_ifc.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from arc.ifc import export_ifc  # noqa: E402
from arc.main import demo_project  # noqa: E402

OUT = BACKEND.parent / "frontend" / "public" / "samples" / "arc-box-house.ifc"


def main() -> None:
    text = export_ifc(demo_project(), filename="arc-box-house.ifc")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({len(text)} bytes)")


if __name__ == "__main__":
    main()
