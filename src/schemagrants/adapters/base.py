"""The adapter interface every data platform implements."""

from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Protocol

from schemagrants.core import Binding, Grant


class AdapterError(Exception):
    """A platform-specific problem: a missing option, driver or connection detail."""


class Connection(Protocol):
    """The two things the tool needs from a database connection."""

    def execute(self, sql: str) -> None: ...

    def query(self, sql: str) -> list[tuple[Any, ...]]: ...

    def close(self) -> None: ...


class DbApiConnection:
    """Wraps any DB-API 2.0 connection (pyodbc, psycopg, databricks-sql, snowflake)."""

    def __init__(self, raw: Any) -> None:
        self.raw = raw

    def execute(self, sql: str) -> None:
        cur = self.raw.cursor()
        try:
            cur.execute(sql)
        finally:
            cur.close()

    def query(self, sql: str) -> list[tuple[Any, ...]]:
        cur = self.raw.cursor()
        try:
            cur.execute(sql)
            return [tuple(row) for row in cur.fetchall()]
        finally:
            cur.close()

    def close(self) -> None:
        self.raw.close()


def env_value(prefix: str, suffix: str, required: bool = True) -> str | None:
    """Read ``{PREFIX}_{SUFFIX}`` from the environment."""
    key = f"{prefix}_{suffix}"
    value = os.environ.get(key)
    if required and not value:
        raise AdapterError(f"environment variable {key} is not set")
    return value


def require_driver(module: str, extra: str) -> Any:
    try:
        return __import__(module, fromlist=["_"])
    except ImportError:
        raise AdapterError(
            f"the '{module}' driver is not installed; run: pip install \"schemagrants[{extra}]\""
        ) from None


_SIMPLE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")


def quote_if_needed(name: str, quote: str = '"') -> str:
    """Quote an identifier only when it is not a plain identifier."""
    if _SIMPLE_IDENT.match(name):
        return name
    return quote + name.replace(quote, quote * 2) + quote


class Adapter(ABC):
    """Translates platform-neutral bindings into one platform's grants and SQL.

    Subclasses set ``name`` and implement ``grants_for``, ``grant_sql`` and
    ``revoke_sql``. Adapters that can read the current grants set
    ``supports_fetch = True`` and implement ``fetch_grants``; the others are
    applied as idempotent scripts.
    """

    name: ClassVar[str]
    #: Spec option that names the database/catalog the schemas live in.
    container_option: ClassVar[str | None] = None
    #: Object types owned by one schema. Unexpected grants on these are drift.
    scoped_object_types: ClassVar[frozenset[str]] = frozenset({"SCHEMA", "ROLE"})
    supports_fetch: ClassVar[bool] = False
    status: ClassVar[str] = "beta"

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        self.options: dict[str, Any] = dict(options or {})
        self.warnings: list[str] = []

    # --- translation -------------------------------------------------------

    @abstractmethod
    def grants_for(self, binding: Binding) -> list[Grant]:
        """The grants that make one binding true on this platform."""

    def setup_sql(self, binding: Binding) -> list[str]:
        """Idempotent statements that must run before the grants (roles, logins, users)."""
        return []

    @abstractmethod
    def grant_sql(self, grant: Grant) -> list[str]:
        """SQL that adds one grant."""

    @abstractmethod
    def revoke_sql(self, grant: Grant) -> list[str]:
        """SQL that removes one grant."""

    def normalize(self, grant: Grant) -> Grant:
        """The form used to compare desired and current grants (for case-insensitive platforms)."""
        return grant

    # --- state -------------------------------------------------------------

    def fetch_grants(self, conn: Connection, bindings: list[Binding]) -> set[Grant]:
        """The grants that exist now on the containers and schemas in ``bindings``."""
        raise AdapterError(f"the {self.name} adapter cannot read current grants yet")

    def connect(self, prefix: str) -> Connection:
        """Open a connection from environment variables starting with ``prefix``."""
        raise AdapterError(f"the {self.name} adapter has no connection support")

    # --- helpers -----------------------------------------------------------

    def container(self, binding: Binding) -> str:
        if not binding.container:
            raise AdapterError(
                f"schema '{binding.schema}' on platform '{binding.platform}' needs the "
                f"'{self.container_option}' option (in the platform, env_options or the schema)"
            )
        return binding.container
