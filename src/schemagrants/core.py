"""Platform-neutral building blocks: access levels, bindings and grants."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Access(str, Enum):
    """The two access levels every schema gets."""

    READER = "reader"
    WRITER = "writer"


class PrincipalKind(str, Enum):
    GROUP = "group"
    SERVICE_ACCOUNT = "service_account"


@dataclass(frozen=True, order=True)
class Binding:
    """One principal getting one access level on one schema, on one platform and environment.

    Bindings are what the spec means. Adapters turn each binding into platform grants.
    """

    platform: str
    env: str
    schema: str
    access: Access
    principal: str
    kind: PrincipalKind
    container: str | None = None
    owner: str | None = None
    layer: str | None = None


@dataclass(frozen=True, order=True)
class Grant:
    """One privilege on one object for one principal, as the platform sees it.

    ``object_type`` is upper case, for example ``SCHEMA``, ``CATALOG``, ``DATABASE``
    or ``ROLE`` (role membership, where ``privilege`` is ``MEMBER``).
    """

    principal: str
    privilege: str
    object_type: str
    object_name: str

    def describe(self) -> str:
        return f"{self.privilege} on {self.object_type} {self.object_name} to {self.principal}"
