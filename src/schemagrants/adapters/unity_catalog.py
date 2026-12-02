"""Databricks Unity Catalog.

Model: the directory group (synced to the Databricks account through SCIM) or the
service principal is granted directly on the schema, plus ``USE CATALOG`` on its
catalog. Schema-level privileges are inherited by every table and view in it.
"""

from __future__ import annotations

from typing import Any

from schemagrants.adapters.base import Adapter, AdapterError, Connection, DbApiConnection, env_value, require_driver
from schemagrants.core import Access, Binding, Grant

READER = ["USE SCHEMA", "SELECT", "EXECUTE", "READ VOLUME"]
WRITER = [*READER, "MODIFY", "CREATE TABLE", "CREATE FUNCTION", "CREATE VOLUME", "WRITE VOLUME"]
CATALOG = ["USE CATALOG"]


def tick(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def qualified(object_name: str) -> str:
    return ".".join(tick(part) for part in object_name.split("."))


class UnityCatalogAdapter(Adapter):
    name = "unity_catalog"
    container_option = "catalog"
    supports_fetch = True

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.reader_privileges: list[str] = self.options.get("reader_privileges", READER)
        self.writer_privileges: list[str] = self.options.get("writer_privileges", WRITER)
        self.catalog_privileges: list[str] = self.options.get("catalog_privileges", CATALOG)

    def grants_for(self, binding: Binding) -> list[Grant]:
        catalog = self.container(binding)
        schema = f"{catalog}.{binding.schema}"
        privileges = self.reader_privileges if binding.access is Access.READER else self.writer_privileges
        grants = [Grant(binding.principal, p, "CATALOG", catalog) for p in self.catalog_privileges]
        grants += [Grant(binding.principal, p, "SCHEMA", schema) for p in privileges]
        return grants

    def grant_sql(self, grant: Grant) -> list[str]:
        self._check_type(grant)
        return [
            f"GRANT {grant.privilege} ON {grant.object_type} {qualified(grant.object_name)} TO {tick(grant.principal)};"
        ]

    def revoke_sql(self, grant: Grant) -> list[str]:
        self._check_type(grant)
        on = f"{grant.object_type} {qualified(grant.object_name)}"
        return [f"REVOKE {grant.privilege} ON {on} FROM {tick(grant.principal)};"]

    @staticmethod
    def _check_type(grant: Grant) -> None:
        if grant.object_type not in {"CATALOG", "SCHEMA"}:
            raise AdapterError(f"unity_catalog cannot handle object type {grant.object_type}")

    def normalize(self, grant: Grant) -> Grant:
        return Grant(grant.principal, grant.privilege.upper(), grant.object_type.upper(), grant.object_name.lower())

    def fetch_grants(self, conn: Connection, bindings: list[Binding]) -> set[Grant]:
        grants: set[Grant] = set()
        catalogs = sorted({self.container(b) for b in bindings})
        schemas = sorted({(self.container(b), b.schema) for b in bindings})
        targets = [("CATALOG", c) for c in catalogs] + [("SCHEMA", f"{c}.{s}") for c, s in schemas]
        for object_type, object_name in targets:
            try:
                rows = conn.query(f"SHOW GRANTS ON {object_type} {qualified(object_name)}")
            except Exception as err:
                self.warnings.append(f"could not read grants on {object_type.lower()} {object_name}: {err}")
                continue
            for principal, action, row_type, row_key in (r[:4] for r in rows):
                # SHOW GRANTS also lists privileges inherited from parents; keep only this object's own.
                if str(row_type).upper() == object_type and str(row_key).lower() == object_name.lower():
                    grants.add(Grant(str(principal), str(action).upper(), object_type, object_name))
        return grants

    def connect(self, prefix: str) -> Connection:
        dbsql = require_driver("databricks.sql", "databricks")
        return DbApiConnection(
            dbsql.connect(
                server_hostname=env_value(prefix, "SERVER_HOSTNAME"),
                http_path=env_value(prefix, "HTTP_PATH"),
                access_token=env_value(prefix, "TOKEN"),
            )
        )
