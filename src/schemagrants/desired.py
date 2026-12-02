"""Turn a spec into the bindings it means."""

from __future__ import annotations

from typing import Any

from schemagrants.core import Access, Binding, PrincipalKind
from schemagrants.naming import group_name
from schemagrants.spec import Spec


def _container(spec: Spec, platform: str, env: str, schema_options: dict[str, Any], key: str | None) -> str | None:
    if key is None:
        return None
    if key in schema_options:
        return str(schema_options[key])
    value = spec.platforms[platform].options_for(env).get(key)
    return None if value is None else str(value)


def build_bindings(spec: Spec, platform: str | None = None, env: str | None = None) -> list[Binding]:
    """Every binding the spec declares, optionally for one platform and/or environment.

    Groups: one reader and one writer group per schema and environment. When
    ``policies.people_write_in_prod`` is false, no writer group is made for PROD
    environments: writes there happen only through service accounts.
    """
    from schemagrants.adapters import get_adapter_class

    prod_envs = set(spec.policies.prod_envs)
    all_envs = list(spec.naming.envs)
    bindings: list[Binding] = []

    for schema in spec.schemas:
        for pname in schema.platforms:
            if platform and pname != platform:
                continue
            key = get_adapter_class(spec.platforms[pname].adapter).container_option
            for e in schema.envs or all_envs:
                if env and e != env:
                    continue
                for access in Access:
                    if access is Access.WRITER and e in prod_envs and not spec.policies.people_write_in_prod:
                        continue
                    bindings.append(
                        Binding(
                            platform=pname,
                            env=e,
                            schema=schema.name,
                            access=access,
                            principal=group_name(
                                spec.naming,
                                platform=pname,
                                schema=schema.name,
                                env=e,
                                access=access,
                                layer=schema.layer,
                            ),
                            kind=PrincipalKind.GROUP,
                            container=_container(spec, pname, e, schema.options, key),
                            owner=schema.owner,
                            layer=schema.layer,
                        )
                    )

    for sa in spec.service_accounts:
        if platform and sa.platform != platform:
            continue
        key = get_adapter_class(spec.platforms[sa.platform].adapter).container_option
        for sname in sa.schemas:
            schema = spec.find_schema(sa.platform, sname)
            for e in sa.envs or schema.envs or all_envs:
                if env and e != env:
                    continue
                if schema.envs and e not in schema.envs:
                    continue
                bindings.append(
                    Binding(
                        platform=sa.platform,
                        env=e,
                        schema=schema.name,
                        access=sa.access,
                        principal=sa.name,
                        kind=PrincipalKind.SERVICE_ACCOUNT,
                        container=_container(spec, sa.platform, e, schema.options, key),
                        owner=schema.owner,
                        layer=schema.layer,
                    )
                )
    return bindings
