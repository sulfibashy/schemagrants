"""Adapter registry: built-in adapters plus any installed through entry points.

A third-party package adds an adapter by declaring, in its pyproject.toml::

    [project.entry-points."schemagrants.adapters"]
    bigquery = "my_package.bigquery:BigQueryAdapter"
"""

from __future__ import annotations

import importlib
from functools import cache
from importlib.metadata import entry_points
from typing import TYPE_CHECKING

from schemagrants.adapters.base import Adapter, AdapterError, Connection, DbApiConnection

if TYPE_CHECKING:
    from schemagrants.spec import Spec

BUILTIN = {
    "sqlserver": "schemagrants.adapters.sqlserver:SqlServerAdapter",
    "unity_catalog": "schemagrants.adapters.unity_catalog:UnityCatalogAdapter",
    "postgres": "schemagrants.adapters.postgres:PostgresAdapter",
    "snowflake": "schemagrants.adapters.snowflake:SnowflakeAdapter",
}

ENTRY_POINT_GROUP = "schemagrants.adapters"


@cache
def available_adapters() -> dict[str, str]:
    """Adapter name -> ``module:Class`` for built-in and plugin adapters."""
    found = dict(BUILTIN)
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        found.setdefault(ep.name, ep.value)
    return found


@cache
def get_adapter_class(name: str) -> type[Adapter]:
    target = available_adapters().get(name)
    if target is None:
        raise AdapterError(f"unknown adapter '{name}'; available: {', '.join(sorted(available_adapters()))}")
    module_name, _, class_name = target.partition(":")
    cls = getattr(importlib.import_module(module_name), class_name)
    if not (isinstance(cls, type) and issubclass(cls, Adapter)):
        raise AdapterError(f"adapter '{name}' ({target}) is not a schemagrants Adapter")
    return cls


def create_adapter(spec: Spec, platform: str, env: str) -> Adapter:
    """The adapter for one platform and environment, with its options resolved."""
    config = spec.platforms[platform]
    return get_adapter_class(config.adapter)(config.options_for(env))


__all__ = [
    "Adapter",
    "AdapterError",
    "Connection",
    "DbApiConnection",
    "available_adapters",
    "create_adapter",
    "get_adapter_class",
]
