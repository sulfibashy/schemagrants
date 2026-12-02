"""Compare what the spec wants with what the platform has, and decide what to change.

Safety rules:

* Grants are added when missing.
* A grant is revoked automatically only when it sits on a schema (or role) the spec
  manages **and** goes to a principal the spec manages (a generated group, a service
  account in the spec, or a role this tool creates). That removes access the spec no
  longer gives, for example a schema dropped from the spec.
* Grants on managed schemas to anyone else (a personal account added by hand) are
  reported as *unmanaged* and revoked only with ``prune=True``.
* Grants on objects the spec does not manage are never touched.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from schemagrants.adapters.base import Adapter
from schemagrants.core import Binding, Grant
from schemagrants.desired import build_bindings
from schemagrants.naming import group_pattern, strip_domain
from schemagrants.spec import Spec


@dataclass
class Plan:
    platform: str
    env: str
    bindings: list[Binding]
    setup: list[str]
    to_grant: list[Grant]
    to_revoke: list[Grant] = field(default_factory=list)
    unmanaged: list[Grant] = field(default_factory=list)
    state_known: bool = True
    pruned: bool = False

    @property
    def has_changes(self) -> bool:
        return bool(self.to_grant or self.to_revoke)

    @property
    def has_drift(self) -> bool:
        return bool(self.to_grant or self.to_revoke or self.unmanaged)

    def statements(self, adapter: Adapter) -> list[str]:
        """The SQL to run, in order: setup, grants, revokes."""
        out: list[str] = []
        if self.to_grant or not self.state_known:
            out.extend(self.setup)
        for g in self.to_grant:
            out.extend(adapter.grant_sql(g))
        for g in self.to_revoke:
            out.extend(adapter.revoke_sql(g))
        return out


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def desired_grants(adapter: Adapter, bindings: list[Binding]) -> tuple[list[Grant], list[str]]:
    grants: dict[Grant, None] = {}
    setup: list[str] = []
    for b in bindings:
        for g in adapter.grants_for(b):
            grants.setdefault(g, None)
        setup.extend(adapter.setup_sql(b))
    return list(grants), _dedupe(setup)


def make_plan(
    spec: Spec,
    platform: str,
    env: str,
    adapter: Adapter,
    actual: set[Grant] | None = None,
    *,
    prune: bool = False,
) -> Plan:
    """Plan the changes for one platform and environment.

    With ``actual=None`` (state unknown, or an adapter that cannot read grants) the plan
    is the full, idempotent set of grants and nothing is revoked.
    """
    bindings = build_bindings(spec, platform=platform, env=env)
    desired, setup = desired_grants(adapter, bindings)

    if actual is None:
        return Plan(platform, env, bindings, setup, sorted(desired), state_known=False)

    norm = adapter.normalize
    desired_by_key = {norm(g): g for g in desired}
    actual_by_key = {norm(g): g for g in actual}

    to_grant = sorted(g for k, g in desired_by_key.items() if k not in actual_by_key)

    managed_objects = {
        (k.object_type, k.object_name) for k in desired_by_key if k.object_type in adapter.scoped_object_types
    }
    containers = {
        (k.object_type, k.object_name) for k in desired_by_key if k.object_type not in adapter.scoped_object_types
    }
    managed_principals = {k.principal for k in desired_by_key}
    pattern = group_pattern(spec.naming)
    service_accounts = {norm(Grant(sa.name, "", "", "")).principal for sa in spec.service_accounts}

    def is_managed(principal_key: str, original: str) -> bool:
        return (
            principal_key in managed_principals
            or principal_key in service_accounts
            or bool(pattern.match(strip_domain(original)))
        )

    to_revoke: list[Grant] = []
    unmanaged: list[Grant] = []
    for key, g in actual_by_key.items():
        if key in desired_by_key:
            continue
        obj = (key.object_type, key.object_name)
        managed = is_managed(key.principal, g.principal)
        if obj in managed_objects:
            (to_revoke if managed else unmanaged).append(g)
        elif obj in containers and managed:
            to_revoke.append(g)

    if prune:
        to_revoke.extend(unmanaged)

    return Plan(
        platform,
        env,
        bindings,
        setup,
        to_grant,
        sorted(to_revoke),
        sorted(unmanaged),
        state_known=True,
        pruned=prune,
    )
