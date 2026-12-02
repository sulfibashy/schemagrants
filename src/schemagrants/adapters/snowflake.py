"""Snowflake.

Model: Snowflake grants privileges to roles, so each directory group is a role
(usually provisioned through SCIM from Entra ID or Okta). Service accounts are
named by the role they use. Future grants cover tables and views created later.

Status: render-only. ``plan`` produces an idempotent script; reading current grants
for drift detection is on the roadmap.
"""

from __future__ import annotations

from typing import Any

from schemagrants.adapters.base import (
    Adapter,
    AdapterError,
    Connection,
    DbApiConnection,
    env_value,
    quote_if_needed,
    require_driver,
)
from schemagrants.core import Access, Binding, Grant, PrincipalKind

READER = {"ALL TABLES": ["SELECT"], "FUTURE TABLES": ["SELECT"], "ALL VIEWS": ["SELECT"], "FUTURE VIEWS": ["SELECT"]}
WRITER_TABLE = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"]
WRITER = {
    "ALL TABLES": WRITER_TABLE,
    "FUTURE TABLES": WRITER_TABLE,
    "ALL VIEWS": ["SELECT"],
    "FUTURE VIEWS": ["SELECT"],
}
BULK_TYPES = {f"{k} IN SCHEMA" for k in READER}


def q(name: str) -> str:
    return quote_if_needed(name, '"')


def qualified(object_name: str) -> str:
    return ".".join(q(part) for part in object_name.split("."))


class SnowflakeAdapter(Adapter):
    name = "snowflake"
    container_option = "database"
    supports_fetch = False
    status = "experimental"
    scoped_object_types = frozenset({"SCHEMA", *BULK_TYPES})

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.create_roles: bool = bool(self.options.get("create_roles", True))

    def grants_for(self, binding: Binding) -> list[Grant]:
        db = self.container(binding)
        schema = f"{db}.{binding.schema}"
        p = binding.principal
        grants = [Grant(p, "USAGE", "DATABASE", db), Grant(p, "USAGE", "SCHEMA", schema)]
        if binding.access is Access.WRITER:
            grants += [Grant(p, priv, "SCHEMA", schema) for priv in ("CREATE TABLE", "CREATE VIEW")]
        bulk = READER if binding.access is Access.READER else WRITER
        for target, privs in bulk.items():
            grants += [Grant(p, priv, f"{target} IN SCHEMA", schema) for priv in privs]
        return grants

    def setup_sql(self, binding: Binding) -> list[str]:
        if binding.kind is not PrincipalKind.GROUP or not self.create_roles:
            return []
        return [f"CREATE ROLE IF NOT EXISTS {q(binding.principal)};"]

    def _on(self, grant: Grant) -> str:
        if grant.object_type in {"DATABASE", "SCHEMA"} or grant.object_type in BULK_TYPES:
            return f"{grant.object_type} {qualified(grant.object_name)}"
        raise AdapterError(f"snowflake cannot handle object type {grant.object_type}")

    def grant_sql(self, grant: Grant) -> list[str]:
        return [f"GRANT {grant.privilege} ON {self._on(grant)} TO ROLE {q(grant.principal)};"]

    def revoke_sql(self, grant: Grant) -> list[str]:
        return [f"REVOKE {grant.privilege} ON {self._on(grant)} FROM ROLE {q(grant.principal)};"]

    def connect(self, prefix: str) -> Connection:
        connector = require_driver("snowflake.connector", "snowflake")
        kwargs = {
            "account": env_value(prefix, "ACCOUNT"),
            "user": env_value(prefix, "USER"),
            "role": env_value(prefix, "ROLE", required=False),
            "warehouse": env_value(prefix, "WAREHOUSE", required=False),
            "authenticator": env_value(prefix, "AUTHENTICATOR", required=False),
            "password": env_value(prefix, "PASSWORD", required=False),
        }
        return DbApiConnection(connector.connect(**{k: v for k, v in kwargs.items() if v}))
