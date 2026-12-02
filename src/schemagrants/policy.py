"""Checks a spec must pass before anything is planned or applied."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from schemagrants.core import PrincipalKind
from schemagrants.desired import build_bindings
from schemagrants.spec import Spec

VALID_GROUP = re.compile(r"^[A-Za-z0-9_\-]+$")


@dataclass(frozen=True)
class Finding:
    level: Literal["error", "warning"]
    code: str
    message: str


def check(spec: Spec) -> list[Finding]:
    """Run every policy check and return the findings, errors first."""
    findings: list[Finding] = []

    if spec.policies.require_owner:
        for schema in spec.schemas:
            if not schema.owner:
                findings.append(Finding("error", "SG001", f"schema '{schema.name}' has no owner to approve access"))

    bindings = build_bindings(spec)
    by_name: dict[str, set[tuple[str, str, str, str]]] = defaultdict(set)
    for b in bindings:
        if b.kind is not PrincipalKind.GROUP:
            continue
        by_name[b.principal].add((b.platform, b.schema.lower(), b.env, b.access.value))

    for name, uses in sorted(by_name.items()):
        if len(name) > spec.naming.max_length:
            findings.append(
                Finding(
                    "error",
                    "SG002",
                    f"group name '{name}' is {len(name)} characters; the limit is {spec.naming.max_length}",
                )
            )
        if not VALID_GROUP.match(name):
            findings.append(
                Finding("error", "SG003", f"group name '{name}' has characters other than letters, digits, '_' and '-'")
            )
        if len(uses) > 1:
            findings.append(
                Finding(
                    "error",
                    "SG004",
                    f"group name '{name}' is generated for {len(uses)} different schemas or environments; "
                    "add {platform} or another field to naming.group",
                )
            )

    if spec.policies.people_write_in_prod:
        findings.append(
            Finding(
                "warning",
                "SG005",
                "policies.people_write_in_prod is true: people can join writer groups in PROD",
            )
        )

    group_suffixes = tuple(sep + code.lower() for code in spec.naming.access.values() for sep in ("-", "_"))
    for sa in spec.service_accounts:
        if sa.name.lower().endswith(group_suffixes):
            findings.append(
                Finding(
                    "warning",
                    "SG006",
                    f"service account '{sa.name}' looks like a group name; service accounts should be "
                    "technical identities, not groups",
                )
            )

    return sorted(findings, key=lambda f: (f.level != "error", f.code, f.message))


def has_errors(findings: list[Finding]) -> bool:
    return any(f.level == "error" for f in findings)
