#!/usr/bin/env python3
"""Convert simple CICS BMS maps to BRICKS map DSL."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class BMSField:
    name: str | None
    row: int
    col: int
    length: int
    attrs: list[str]
    initial: str | None
    color: str | None
    hilight: str | None


@dataclass
class BMSMap:
    name: str
    rows: int
    cols: int
    fields: list[BMSField]
    cursor: str | tuple[int, int] | None


def strip_continuation(line: str) -> tuple[str, bool]:
    line = line.rstrip("\n\r")
    if len(line) >= 72 and line[71:72].strip():
        return line[:71].rstrip(), True
    if re.search(r"\s+X\s*$", line):
        return re.sub(r"\s+X\s*$", "", line).rstrip(), True
    return line.rstrip(), False


def logical_bms_statements(text: str) -> list[str]:
    statements: list[str] = []
    current = ""

    for raw in text.splitlines():
        if raw.startswith("//") or raw.strip() in {"/*", ""}:
            continue
        if raw.lstrip().startswith("*"):
            continue

        line, continues = strip_continuation(raw)
        stripped = line.strip()
        if not stripped:
            continue

        current = f"{current} {stripped}".strip() if current else stripped
        if not continues:
            statements.append(current)
            current = ""

    if current:
        statements.append(current)
    return statements


def split_top_level_commas(value: str) -> list[str]:
    parts: list[str] = []
    start = 0
    depth = 0
    quote: str | None = None

    for index, char in enumerate(value):
        if quote:
            if char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            parts.append(value[start:index].strip())
            start = index + 1

    parts.append(value[start:].strip())
    return [part for part in parts if part]


def parse_assignments(value: str) -> dict[str, str]:
    assignments: dict[str, str] = {}
    for part in split_top_level_commas(value):
        if "=" not in part:
            continue
        key, item = part.split("=", 1)
        assignments[key.strip().upper()] = item.strip()
    return assignments


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    return value.replace("''", "'")


def parse_pair(value: str, key: str) -> tuple[int, int]:
    match = re.fullmatch(r"\(\s*(\d+)\s*,\s*(\d+)\s*\)", value)
    if not match:
        raise ValueError(f"Invalid {key}: {value}")
    return int(match.group(1)), int(match.group(2))


def parse_attrb(value: str | None) -> list[str]:
    if not value:
        return []
    value = value.strip()
    if value.startswith("(") and value.endswith(")"):
        value = value[1:-1]
    return [part.strip().upper() for part in split_top_level_commas(value) if part.strip()]


def parse_bms(text: str, override_name: str | None = None) -> BMSMap:
    map_name: str | None = None
    rows = 24
    cols = 80
    fields: list[BMSField] = []
    cursor: str | tuple[int, int] | None = None

    for statement in logical_bms_statements(text):
        mdi = re.match(r"^(?P<name>[A-Z0-9_#$@]+)\s+DFHMDI\s+(?P<body>.*)$", statement, re.I)
        if mdi:
            map_name = mdi.group("name").upper()
            values = parse_assignments(mdi.group("body"))
            if "SIZE" in values:
                rows, cols = parse_pair(values["SIZE"], "SIZE")
            continue

        if "DFHMDF" not in statement.upper():
            continue

        field_match = re.match(
            r"^(?:(?P<name>[A-Z0-9_#$@]+)\s+)?DFHMDF\s+(?P<body>.*)$",
            statement,
            re.I,
        )
        if not field_match:
            continue

        values = parse_assignments(field_match.group("body"))
        if "POS" not in values or "LENGTH" not in values:
            continue

        bms_row, bms_col = parse_pair(values["POS"], "POS")
        name = field_match.group("name")
        name = name.upper() if name else None
        attrs = parse_attrb(values.get("ATTRB"))
        field = BMSField(
            name=name,
            row=bms_row - 1,
            col=bms_col - 1,
            length=int(values["LENGTH"]),
            attrs=attrs,
            initial=unquote(values["INITIAL"]) if "INITIAL" in values else None,
            color=values.get("COLOR", "").strip().upper() or None,
            hilight=values.get("HILIGHT", "").strip().upper() or None,
        )
        fields.append(field)

        if "IC" in attrs:
            cursor = name if name else (field.row, field.col)

    if not map_name and not override_name:
        raise ValueError("No DFHMDI map definition found")

    return BMSMap(
        name=(override_name or map_name or "").upper(),
        rows=rows,
        cols=cols,
        fields=fields,
        cursor=cursor,
    )


def bricks_attrs(field: BMSField, input_field: bool) -> list[str]:
    bms = set(field.attrs)
    attrs: list[str] = []

    if "UNPROT" in bms:
        if not input_field:
            attrs.append("UNPROT")
    else:
        attrs.append("PROT")

    if "BRT" in bms:
        attrs.append("BRIGHT")
    if "NORM" in bms:
        pass
    if "DRK" in bms:
        attrs.append("HIDDEN")
    if "NUM" in bms:
        attrs.append("NUMERIC")
    if "MDT" in bms:
        attrs.append("MDT")

    hilight = field.hilight
    if hilight == "UNDERLINE":
        attrs.append("UNDERSCORE")
    elif hilight == "BLINK":
        attrs.append("BLINK")
    elif hilight == "REVERSE":
        attrs.append("REVERSE")

    if field.color:
        color = "WHITE" if field.color == "NEUTRAL" else field.color
        attrs.append(f"COLOR={color}")

    return attrs


def quote_bricks(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_field(field: BMSField) -> str:
    has_initial = field.initial is not None
    if not field.name and not has_initial and "ASKIP" in set(field.attrs):
        return f"  STOP AT {field.row},{field.col}"

    is_unprotected = "UNPROT" in set(field.attrs)
    input_field = bool(field.name) and not has_initial
    verb = "INPUT" if input_field else "FIELD"
    name = f" {field.name:<8}" if field.name and (input_field or not has_initial) else ""
    attrs = bricks_attrs(field, input_field)
    attr_text = f" {' '.join(attrs)}" if attrs else ""
    literal = f" {quote_bricks(field.initial or '')}" if has_initial else ""
    if is_unprotected and not input_field:
        attr_text = f" UNPROT{attr_text}" if "UNPROT" not in attr_text else attr_text
    return f"  {verb}{name} AT {field.row},{field.col} LEN {field.length}{attr_text}{literal}"


def render_bricks(bms_map: BMSMap) -> str:
    lines = [
        f"* Generated from BMS map {bms_map.name}",
        f"MAP {bms_map.name} SIZE {bms_map.rows}x{bms_map.cols}",
    ]
    lines.extend(render_field(field) for field in bms_map.fields)

    if isinstance(bms_map.cursor, str):
        lines.append(f"  CURSOR AT {bms_map.cursor}")
    elif isinstance(bms_map.cursor, tuple):
        lines.append(f"  CURSOR AT {bms_map.cursor[0]},{bms_map.cursor[1]}")

    lines.append("ENDMAP")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert CICS BMS source to BRICKS .map DSL")
    parser.add_argument("input", type=Path, help="BMS source member or JCL containing BMS")
    parser.add_argument("output", type=Path, nargs="?", help="Output .map file; stdout when omitted")
    parser.add_argument("--map", dest="map_name", help="Override output map name")
    args = parser.parse_args(argv)

    bms_map = parse_bms(args.input.read_text(), args.map_name)
    output = render_bricks(bms_map)

    if args.output:
        args.output.write_text(output)
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
