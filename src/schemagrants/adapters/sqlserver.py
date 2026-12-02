"""Microsoft SQL Server, Azure SQL and Fabric/Synapse SQL.

Model: the directory group becomes a Windows login and database user, which is a
member of a schema role (``<schema>_reader`` / ``<schema>_writer``). The roles hold
schema-level grants, so new tables and views are covered without new grants.
"""

from __future__ import annotations

from typing import Any

from schemagrants.adapters.base import Adapter, AdapterError, Connection, DbApiConnection, env_value, require_driver
from schemagrants.core import Access, Binding, Grant, PrincipalKind

READER = ["SELECT", "VIEW DEFINITION"]
WRITER = ["SELECT", "VIEW DEFINITION", "INSERT", "UPDATE", "DELETE", "EXECUTE", "ALTER"]
WRITER_DATABASE = ["CREATE TABLE", "CREATE VIEW"]


def bracket(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def nstr(value: str) -> str:
    return "N'" + value.replace("'", "''") + "'"


class SqlServerAdapter(Adapter):
    name = "sqlserver"
    container_option = "database"
    supports_fetch = True

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.domain: str | None = self.options.get("domain")
        self.role_template: str = self.options.get("role_name", "{schema}_{access}")
        self.create_logins: bool = bool(self.options.get("create_logins", True))
        self.reader_privileges: list[str] = self.options.get("reader_privileges", READER)
        self.writer_privileges: list[str] = self.options.get("writer_privileges", WRITER)
        self.writer_database_privileges: list[str] = self.options.get("writer_database_privileges", WRITER_DATABASE)

    # --- names -------------------------------------------------------------

    def role_name(self, schema: str, access: Access) -> str:
        return self.role_template.format(schema=schema, access=access.value).lower()

    def login_name(self, binding: Binding) -> str:
        if binding.kind is PrincipalKind.GROUP and self.domain and "\\" not in binding.principal:
            return f"{self.domain}\\{binding.principal}"
        return binding.principal

    # --- translation -------------------------------------------------------

    def grants_for(self, binding: Binding) -> list[Grant]:
        db = self.container(binding)
        role = self.role_name(binding.schema, binding.access)
        privileges = self.reader_privileges if binding.access is Access.READER else self.writer_privileges
        grants = [Grant(role, p, "SCHEMA", f"{db}.{binding.schema}") for p in privileges]
        if binding.access is Access.WRITER:
            grants += [Grant(role, p, "DATABASE", db) for p in self.writer_database_privileges]
        grants.append(Grant(self.login_name(binding), "MEMBER", "ROLE", f"{db}.{role}"))
        return grants

    def setup_sql(self, binding: Binding) -> list[str]:
        db = self.container(binding)
        role = self.role_name(binding.schema, binding.access)
        login = self.login_name(binding)
        stmts = [
            f"USE {bracket(db)}; IF NOT EXISTS (SELECT 1 FROM sys.database_principals "
            f"WHERE name = {nstr(role)} AND type = 'R') CREATE ROLE {bracket(role)};"
        ]
        windows = "\\" in login
        if windows and self.create_logins:
            stmts.append(
                f"IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = {nstr(login)}) "
                f"CREATE LOGIN {bracket(login)} FROM WINDOWS;"
            )
        stmts.append(
            f"USE {bracket(db)}; IF NOT EXISTS (SELECT 1 FROM sys.database_principals "
            f"WHERE name = {nstr(login)}) CREATE USER {bracket(login)} FOR LOGIN {bracket(login)};"
        )
        return stmts

    @staticmethod
    def _split(object_name: str) -> tuple[str, str]:
        db, _, rest = object_name.partition(".")
        return db, rest

    def grant_sql(self, grant: Grant) -> list[str]:
        if grant.object_type == "SCHEMA":
            db, schema = self._split(grant.object_name)
            on = f"SCHEMA::{bracket(schema)}"
            return [f"USE {bracket(db)}; GRANT {grant.privilege} ON {on} TO {bracket(grant.principal)};"]
        if grant.object_type == "DATABASE":
            return [f"USE {bracket(grant.object_name)}; GRANT {grant.privilege} TO {bracket(grant.principal)};"]
        if grant.object_type == "ROLE":
            db, role = self._split(grant.object_name)
            return [f"USE {bracket(db)}; ALTER ROLE {bracket(role)} ADD MEMBER {bracket(grant.principal)};"]
        raise AdapterError(f"sqlserver cannot grant on object type {grant.object_type}")

    def revoke_sql(self, grant: Grant) -> list[str]:
        if grant.object_type == "SCHEMA":
            db, schema = self._split(grant.object_name)
            on = f"SCHEMA::{bracket(schema)}"
            return [f"USE {bracket(db)}; REVOKE {grant.privilege} ON {on} FROM {bracket(grant.principal)};"]
        if grant.object_type == "DATABASE":
            return [f"USE {bracket(grant.object_name)}; REVOKE {grant.privilege} FROM {bracket(grant.principal)};"]
        if grant.object_type == "ROLE":
            db, role = self._split(grant.object_name)
            return [f"USE {bracket(db)}; ALTER ROLE {bracket(role)} DROP MEMBER {bracket(grant.principal)};"]
        raise AdapterError(f"sqlserver cannot revoke on object type {grant.object_type}")

    def normalize(self, grant: Grant) -> Grant:
        return Grant(
            grant.principal.casefold(),
            grant.privilege.upper(),
            grant.object_type.upper(),
            grant.object_name.casefold(),
        )

    # --- state -------------------------------------------------------------

    def fetch_grants(self, conn: Connection, bindings: list[Binding]) -> set[Grant]:
        grants: set[Grant] = set()
        databases = sorted({self.container(b) for b in bindings})
        db_privs = ", ".join(nstr(p) for p in sorted({*self.writer_database_privileges}))
        for db in databases:
            d = bracket(db)
            perms = conn.query(
                "SELECT pr.name, p.permission_name, p.class_desc, s.name "
                f"FROM {d}.sys.database_permissions p "
                f"JOIN {d}.sys.database_principals pr ON pr.principal_id = p.grantee_principal_id "
                f"LEFT JOIN {d}.sys.schemas s ON p.class = 3 AND s.schema_id = p.major_id "
                "WHERE p.state IN ('G', 'W') AND (p.class = 3 OR "
                f"(p.class = 0 AND p.permission_name IN ({db_privs})))"
            )
            for principal, permission, class_desc, schema in perms:
                if class_desc == "SCHEMA" and schema:
                    grants.add(Grant(principal, permission, "SCHEMA", f"{db}.{schema}"))
                elif class_desc == "DATABASE":
                    grants.add(Grant(principal, permission, "DATABASE", db))
            members = conn.query(
                "SELECT r.name, m.name "
                f"FROM {d}.sys.database_role_members rm "
                f"JOIN {d}.sys.database_principals r ON r.principal_id = rm.role_principal_id "
                f"JOIN {d}.sys.database_principals m ON m.principal_id = rm.member_principal_id"
            )
            for role, member in members:
                grants.add(Grant(member, "MEMBER", "ROLE", f"{db}.{role}"))
        return grants

    def connect(self, prefix: str) -> Connection:
        pyodbc = require_driver("pyodbc", "sqlserver")
        conn_str = env_value(prefix, "ODBC")
        return DbApiConnection(pyodbc.connect(conn_str, autocommit=True))
