"""Access matrix: which groups and service accounts reach which schema, and who approves."""

from __future__ import annotations

import csv
import io
import json

from schemagrants.core import PrincipalKind
from schemagrants.desired import build_bindings
from schemagrants.spec import Spec

COLUMNS = ["platform", "env", "schema", "layer", "access", "principal", "kind", "owner", "approved_by"]


def access_rows(spec: Spec, platform: str | None = None, env: str | None = None) -> list[dict[str, str]]:
    rows = []
    for b in sorted(
        build_bindings(spec, platform=platform, env=env),
        key=lambda b: (b.platform, b.env, b.schema.lower(), b.access.value, b.kind.value, b.principal),
    ):
        if b.kind is PrincipalKind.GROUP:
            approved = f"requester's team + {b.owner}" if b.owner else "requester's team"
        else:
            approved = "code change (service account)"
        rows.append(
            {
                "platform": b.platform,
                "env": b.env,
                "schema": b.schema,
                "layer": b.layer or "",
                "access": b.access.value,
                "principal": b.principal,
                "kind": b.kind.value,
                "owner": b.owner or "",
                "approved_by": approved,
            }
        )
    return rows


def render_rows(rows: list[dict[str, str]], fmt: str, columns: list[str] | None = None) -> str:
    columns = columns or COLUMNS
    if fmt == "json":
        return json.dumps([{c: r[c] for c in columns} for r in rows], indent=2)
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()
    if fmt == "markdown":
        lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
        lines += ["| " + " | ".join(r[c] for c in columns) + " |" for r in rows]
        return "\n".join(lines) + "\n"
    raise ValueError(f"unknown format {fmt}")
