"""Minimal ISO 10303-21 (STEP Physical File) reader/writer.

Arc owns its IFC text adapter: no IfcOpenShell dependency at runtime. This
module implements only what the IFC adapter and corpus inspection need —
entity instances, references, typed values, enums, lists, strings and numbers.

STEP is a flat text list of entity instances, not a scene tree::

    #42=IFCWALL('guid',#5,'w-south',$,$,#65,#102,$,.SOLIDWALL.);

Relationships between instances are references (``#42``). The reader keeps
that graph intact so callers can resolve it with their own domain logic.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Iterable


# ---------------------------------------------------------------------------
# Parsed value types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Ref:
    """Reference to another entity instance (``#123``)."""

    id: int


@dataclass(frozen=True)
class Enum:
    """STEP enumeration value (``.SOLIDWALL.``); ``name`` has no dots."""

    name: str


@dataclass(frozen=True)
class Typed:
    """Typed parameter value (``IFCLABEL('x')``, ``IFCREAL(1.2)``)."""

    name: str
    args: tuple[Any, ...]


class _Star:
    """The STEP derived-value placeholder ``*``."""

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "*"


STAR = _Star()


@dataclass
class Entity:
    id: int
    type: str
    args: list[Any]


@dataclass
class StepFile:
    header: str
    schema: str
    entities: dict[int, Entity]

    def of_type(self, *types: str) -> list[Entity]:
        wanted = {t.upper() for t in types}
        return [e for e in self.entities.values() if e.type.upper() in wanted]

    def get(self, ref: Ref | int | None) -> Entity | None:
        if isinstance(ref, Ref):
            return self.entities.get(ref.id)
        if isinstance(ref, int):
            return self.entities.get(ref)
        return None


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------


def fmt_real(value: float) -> str:
    """Format a Python float as a STEP REAL.

    Uses the shortest round-trippable representation (Python's ``repr``) so a
    value written and read back is bit-identical. STEP requires a decimal point
    or exponent for REAL values.
    """
    v = float(value)
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError(f"non-finite real cannot be written to STEP: {value!r}")
    s = repr(v)
    if "e" in s or "E" in s:
        mantissa, exponent = re.split("[eE]", s)
        if "." not in mantissa:
            mantissa += "."
        return f"{mantissa}E{int(exponent)}"
    if "." not in s:
        s += "."
    return s


def fmt_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _format_arg(value: Any) -> str:
    if value is None:
        return "$"
    if value is STAR:
        return "*"
    if isinstance(value, Ref):
        return f"#{value.id}"
    if isinstance(value, Enum):
        return f".{value.name}."
    if isinstance(value, Typed):
        inner = ",".join(_format_arg(a) for a in value.args)
        return f"{value.name}({inner})"
    if isinstance(value, bool):
        raise TypeError("use Enum('T') / Enum('F') for STEP booleans")
    if isinstance(value, str):
        return fmt_string(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return fmt_real(value)
    if isinstance(value, (list, tuple)):
        return "(" + ",".join(_format_arg(a) for a in value) + ")"
    raise TypeError(f"cannot format STEP value {value!r}")


class StepWriter:
    """Collects entity instances and serialises a complete STEP file."""

    def __init__(self) -> None:
        self._entities: list[tuple[int, str, list[Any]]] = []

    def add(self, entity_type: str, *args: Any) -> Ref:
        entity_id = len(self._entities) + 1
        self._entities.append((entity_id, entity_type.upper(), list(args)))
        return Ref(entity_id)

    def data_section(self) -> str:
        lines = []
        for entity_id, entity_type, args in self._entities:
            formatted = ",".join(_format_arg(a) for a in args)
            lines.append(f"#{entity_id}={entity_type}({formatted});")
        return "\n".join(lines)

    def text(
        self,
        *,
        filename: str,
        timestamp: str = "2026-01-01T00:00:00",
        schema: str = "IFC4",
        description: str = "ViewDefinition [ReferenceView_V1.2]",
        author: str = "Arc",
        organization: str = "Arc",
        originating_system: str = "Arc IFC4 writer 0.1.0",
        authorization: str = "",
    ) -> str:
        header = "\n".join(
            [
                "ISO-10303-21;",
                "HEADER;",
                f"FILE_DESCRIPTION(({fmt_string(description)}),'2;1');",
                "FILE_NAME("
                + ",".join(
                    [
                        fmt_string(filename),
                        fmt_string(timestamp),
                        f"({fmt_string(author)})",
                        f"({fmt_string(organization)})",
                        fmt_string(originating_system),
                        fmt_string(originating_system),
                        fmt_string(authorization),
                    ]
                )
                + ");",
                f"FILE_SCHEMA(({fmt_string(schema)}));",
                "ENDSEC;",
                "DATA;",
            ]
        )
        return f"{header}\n{self.data_section()}\nENDSEC;\nEND-ISO-10303-21;\n"


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------

_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']*)'", re.IGNORECASE)


class StepSyntaxError(ValueError):
    """Raised when the DATA section cannot be parsed."""


def _strip_comments(text: str) -> str:
    """Remove ``/* ... */`` comments outside of quoted strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                in_string = False
            i += 1
            continue
        if ch == "'":
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                break
            i = end + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class _DataParser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.n = len(text)

    def _skip_ws(self) -> None:
        while self.pos < self.n and self.text[self.pos] in " \t\r\n":
            self.pos += 1

    def _peek(self) -> str:
        return self.text[self.pos] if self.pos < self.n else ""

    def _expect(self, ch: str) -> None:
        self._skip_ws()
        if self.pos >= self.n or self.text[self.pos] != ch:
            got = self.text[self.pos : self.pos + 12]
            raise StepSyntaxError(f"expected {ch!r} at offset {self.pos}, got {got!r}")
        self.pos += 1

    def _read_name(self) -> str:
        start = self.pos
        while self.pos < self.n and (
            self.text[self.pos].isalnum() or self.text[self.pos] in "_"
        ):
            self.pos += 1
        return self.text[start : self.pos]

    def _read_string(self) -> str:
        # Opening quote already consumed by caller? No: consume here.
        self._expect("'")
        chars: list[str] = []
        while self.pos < self.n:
            ch = self.text[self.pos]
            if ch == "'":
                if self.pos + 1 < self.n and self.text[self.pos + 1] == "'":
                    chars.append("'")
                    self.pos += 2
                    continue
                self.pos += 1
                return "".join(chars)
            chars.append(ch)
            self.pos += 1
        raise StepSyntaxError("unterminated STEP string")

    def _read_number(self) -> int | float:
        start = self.pos
        while self.pos < self.n and self.text[self.pos] in "+-0123456789.eE":
            self.pos += 1
        raw = self.text[start : self.pos]
        if not raw:
            raise StepSyntaxError(f"expected number at offset {start}")
        # STEP reals sometimes end with a trailing dot ("8.")
        try:
            if any(c in raw for c in ".eE"):
                return float(raw)
            return int(raw)
        except ValueError as exc:
            raise StepSyntaxError(f"bad number {raw!r} at offset {start}") from exc

    def _read_enum(self) -> Enum:
        self._expect(".")
        start = self.pos
        while self.pos < self.n and self.text[self.pos] != ".":
            self.pos += 1
        name = self.text[start : self.pos]
        self._expect(".")
        return Enum(name)

    def _read_value(self) -> Any:
        self._skip_ws()
        if self.pos >= self.n:
            raise StepSyntaxError("unexpected end of STEP data")
        ch = self.text[self.pos]
        if ch == "$":
            self.pos += 1
            return None
        if ch == "*":
            self.pos += 1
            return STAR
        if ch == "#":
            self.pos += 1
            start = self.pos
            while self.pos < self.n and self.text[self.pos].isdigit():
                self.pos += 1
            if start == self.pos:
                raise StepSyntaxError(f"bad reference at offset {start}")
            return Ref(int(self.text[start : self.pos]))
        if ch == "'":
            return self._read_string()
        if ch == ".":
            return self._read_enum()
        if ch == "(":
            return self._read_list()
        if ch in "+-" or ch.isdigit():
            return self._read_number()
        if ch.isalpha() or ch == "_":
            name = self._read_name().upper()
            self._skip_ws()
            if self._peek() == "(":
                args = self._read_list()
                return Typed(name, tuple(args))
            # Bare identifier (rare) — keep as typed with no args.
            return Typed(name, ())
        raise StepSyntaxError(
            f"unexpected character {ch!r} at offset {self.pos}"
        )

    def _read_list(self) -> list[Any]:
        self._expect("(")
        items: list[Any] = []
        self._skip_ws()
        if self._peek() == ")":
            self.pos += 1
            return items
        while True:
            items.append(self._read_value())
            self._skip_ws()
            ch = self._peek()
            if ch == ",":
                self.pos += 1
                continue
            if ch == ")":
                self.pos += 1
                break
            raise StepSyntaxError(
                f"expected ',' or ')' at offset {self.pos}, got {ch!r}"
            )
        return items

    def parse(self) -> dict[int, Entity]:
        entities: dict[int, Entity] = {}
        while True:
            self._skip_ws()
            if self.pos >= self.n:
                break
            if self._peek() != "#":
                # Skip any trailing non-entity noise up to the next ';'
                semi = self.text.find(";", self.pos)
                if semi == -1:
                    break
                self.pos = semi + 1
                continue
            self.pos += 1
            start = self.pos
            while self.pos < self.n and self.text[self.pos].isdigit():
                self.pos += 1
            entity_id = int(self.text[start : self.pos])
            self._expect("=")
            self._skip_ws()
            if self._peek() == "(":
                # Complex entity instance: parse parts, keep the first type.
                parts = self._read_list()
                first_type = parts[0].name if parts and isinstance(parts[0], Typed) else "COMPLEX"
                entities[entity_id] = Entity(entity_id, first_type, [parts])
            else:
                entity_type = self._read_name().upper()
                args = self._read_list()
                entities[entity_id] = Entity(entity_id, entity_type, args)
            self._expect(";")
        return entities


def parse_step(text: str) -> StepFile:
    """Parse a STEP Physical File into header metadata + entity graph."""
    upper = text.upper()
    data_idx = upper.find("DATA;")
    if data_idx == -1:
        raise StepSyntaxError("STEP file has no DATA section")
    header = text[:data_idx]
    rest = text[data_idx + len("DATA;") :]
    upper_rest = rest.upper()
    end_idx = upper_rest.rfind("ENDSEC;")
    data_text = rest[:end_idx] if end_idx != -1 else rest
    data_text = _strip_comments(data_text)
    match = _SCHEMA_RE.search(header)
    schema = match.group(1).upper() if match else ""
    entities = _DataParser(data_text).parse()
    return StepFile(header=header, schema=schema, entities=entities)


# ---------------------------------------------------------------------------
# IFC GlobalId (compressed UUID) helpers
# ---------------------------------------------------------------------------

_GUID_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
_ARC_GUID_NAMESPACE = uuid.UUID("6b1f3c52-8e1e-4c1e-9f9b-2a6c1f0a7d10")


def deterministic_guid(*parts: str) -> str:
    """Stable 22-char IFC GlobalId derived from a namespace + key parts."""
    name = "\x1f".join(parts)
    return compress_uuid(uuid.uuid5(_ARC_GUID_NAMESPACE, name))


def compress_uuid(value: uuid.UUID) -> str:
    n = value.int
    out: list[str] = []
    for _ in range(21):
        out.append(_GUID_CHARS[n & 0x3F])
        n >>= 6
    out.append(_GUID_CHARS[n & 0x3])
    return "".join(reversed(out))


def iter_refs(value: Any) -> Iterable[Ref]:
    """Yield every Ref nested inside a parsed STEP value."""
    if isinstance(value, Ref):
        yield value
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from iter_refs(item)
    elif isinstance(value, Typed):
        for item in value.args:
            yield from iter_refs(item)
