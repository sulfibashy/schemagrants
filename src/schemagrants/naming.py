"""Building and recognising group names from the naming template."""

from __future__ import annotations

import re
import string

from schemagrants.core import Access
from schemagrants.spec import Naming


def _apply_case(value: str, case: str) -> str:
    if case == "upper":
        return value.upper()
    if case == "lower":
        return value.lower()
    return value


def group_name(
    naming: Naming,
    *,
    platform: str,
    schema: str,
    env: str,
    access: Access,
    layer: str | None = None,
) -> str:
    """The directory group name for one schema, environment and access level."""
    values = {
        "platform": naming.platform_codes.get(platform, platform),
        "schema": schema,
        "env": naming.envs[env],
        "access": naming.access[access.value],
        "layer": layer or "",
    }
    return _apply_case(naming.group.format(**values), naming.case)


def group_pattern(naming: Naming) -> re.Pattern[str]:
    """A regex matching any name the template can produce, used to spot managed groups."""
    parts: list[str] = []
    for literal, field, _, _ in string.Formatter().parse(naming.group):
        parts.append(re.escape(literal))
        if not field:
            continue
        if field == "env":
            parts.append("(?:" + "|".join(re.escape(v) for v in naming.envs.values()) + ")")
        elif field == "access":
            parts.append("(?:" + "|".join(re.escape(v) for v in naming.access.values()) + ")")
        else:
            parts.append(r"[A-Za-z0-9_]+")
    flags = re.IGNORECASE if naming.case != "preserve" else 0
    return re.compile("^" + "".join(parts) + "$", flags)


def strip_domain(principal: str) -> str:
    """``CORP\\GROUP`` -> ``GROUP``; ``group@corp.com`` stays as it is."""
    return principal.rsplit("\\", 1)[-1]
