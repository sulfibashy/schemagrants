"""PostgreSQL (also a starting point for Redshift and other Postgres-compatible engines).

Model: each directory group is a Postgres role (synced from the directory, or
created here as NOLOGIN). Schema usage plus privileges on all current tables, and
default privileges for future tables, so new tables are covered too.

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

READER_TABLES = ["SELECT"]
WRITER_TABLES = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"]


def q(name: str) -> str:
    return quote_if_needed(name, '"')


def literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class PostgresAdapter(Adapter):
    name = "postgres"
    container_option = "database"
    supports_fetch = False
    status = "experimental"
    scoped_object_types = frozenset({"SCHEMA", "ALL TABLES IN SCHEMA", "DEFAULT TABLES IN SCHEMA"})

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.create_roles: bool = bool(self.options.get("create_roles", True))
        self.default_privileges_for: str | None = self.options.get("default_privileges_for")

    def grants_for(self, binding: Binding) -> list[Grant]:
        p, s = binding.principal, binding.schema
        schema_privs = ["USAGE"] if binding.access is Access.READER else ["USAGE", "CREATE"]
        table_privs = READER_TABLES if binding.access is Access.READER else WRITER_TABLES
        grants = [Grant(p, priv, "SCHEMA", s) for priv in schema_privs]
        grants += [Grant(p, priv, "ALL TABLES IN SCHEMA", s) for priv in table_privs]
        grants += [Grant(p, priv, "DEFAULT TABLES IN SCHEMA", s) for priv in table_privs]
        return grants

    def setup_sql(self, binding: Binding) -> list[str]:
        if binding.kind is not PrincipalKind.GROUP or not self.create_roles:
            return []
        return [
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = "
            f"{literal(binding.principal)}) THEN CREATE ROLE {q(binding.principal)} NOLOGIN; END IF; END $$;"
        ]

    def _default_prefix(self) -> str:
        if self.default_privileges_for:
            return f"ALTER DEFAULT PRIVILEGES FOR ROLE {q(self.default_privileges_for)}"
        return "ALTER DEFAULT PRIVILEGES"

    def grant_sql(self, grant: Grant) -> list[str]:
        p, s = q(grant.principal), q(grant.object_name)
        if grant.object_type == "SCHEMA":
            return [f"GRANT {grant.privilege} ON SCHEMA {s} TO {p};"]
        if grant.object_type == "ALL TABLES IN SCHEMA":
            return [f"GRANT {grant.privilege} ON ALL TABLES IN SCHEMA {s} TO {p};"]
        if grant.object_type == "DEFAULT TABLES IN SCHEMA":
            return [f"{self._default_prefix()} IN SCHEMA {s} GRANT {grant.privilege} ON TABLES TO {p};"]
        raise AdapterError(f"postgres cannot grant on object type {grant.object_type}")

    def revoke_sql(self, grant: Grant) -> list[str]:
        p, s = q(grant.principal), q(grant.object_name)
        if grant.object_type == "SCHEMA":
            return [f"REVOKE {grant.privilege} ON SCHEMA {s} FROM {p};"]
        if grant.object_type == "ALL TABLES IN SCHEMA":
            return [f"REVOKE {grant.privilege} ON ALL TABLES IN SCHEMA {s} FROM {p};"]
        if grant.object_type == "DEFAULT TABLES IN SCHEMA":
            return [f"{self._default_prefix()} IN SCHEMA {s} REVOKE {grant.privilege} ON TABLES FROM {p};"]
        raise AdapterError(f"postgres cannot revoke on object type {grant.object_type}")

    def connect(self, prefix: str) -> Connection:
        psycopg = require_driver("psycopg", "postgres")
        return DbApiConnection(psycopg.connect(env_value(prefix, "DSN"), autocommit=True))
