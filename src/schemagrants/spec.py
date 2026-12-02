"""The access spec: a YAML file that declares schemas, owners, platforms and service accounts."""

from __future__ import annotations

import string
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from schemagrants.core import Access

NAMING_FIELDS = {"platform", "schema", "env", "access", "layer"}


class SpecError(Exception):
    """The spec file cannot be read or does not describe a valid setup."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Naming(_Model):
    """How IDAM / directory group names are built."""

    group: str = "{platform}-{schema}-{env}-{access}"
    case: Literal["upper", "lower", "preserve"] = "upper"
    envs: dict[str, str] = Field(default_factory=lambda: {"prod": "PR", "nonprod": "NP"})
    access: dict[str, str] = Field(default_factory=lambda: {"reader": "READER", "writer": "WRITER"})
    platform_codes: dict[str, str] = Field(default_factory=dict)
    max_length: int = 64

    @model_validator(mode="after")
    def _check(self) -> Naming:
        fields = {f for _, f, _, _ in string.Formatter().parse(self.group) if f}
        unknown = fields - NAMING_FIELDS
        if unknown:
            raise ValueError(f"naming.group uses unknown fields {sorted(unknown)}; allowed: {sorted(NAMING_FIELDS)}")
        for needed in ("schema", "env", "access"):
            if needed not in fields:
                raise ValueError(f"naming.group must contain {{{needed}}} to keep names unique")
        if not self.envs:
            raise ValueError("naming.envs needs at least one environment")
        missing = {a.value for a in Access} - set(self.access)
        if missing:
            raise ValueError(f"naming.access is missing codes for {sorted(missing)}")
        return self


class Policies(_Model):
    """Rules the spec must follow."""

    people_write_in_prod: bool = False
    require_owner: bool = True
    prod_envs: list[str] = Field(default_factory=lambda: ["prod"])


class Platform(_Model):
    """A data platform the spec applies to, such as one SQL Server or one Databricks metastore."""

    adapter: str
    options: dict[str, Any] = Field(default_factory=dict)
    env_options: dict[str, dict[str, Any]] = Field(default_factory=dict)
    connections: dict[str, str] = Field(
        default_factory=dict,
        description="Environment -> prefix of the environment variables holding connection details.",
    )

    def options_for(self, env: str) -> dict[str, Any]:
        merged = dict(self.options)
        merged.update(self.env_options.get(env, {}))
        return merged


class SchemaSpec(_Model):
    """A schema that gets reader and writer groups."""

    name: str
    platforms: list[str]
    owner: str | None = None
    layer: str | None = None
    description: str | None = None
    envs: list[str] | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class ServiceAccount(_Model):
    """A technical identity (job, Power BI, scheduler) mapped to a schema role in code."""

    name: str
    platform: str
    schemas: list[str]
    access: Access
    envs: list[str] | None = None
    description: str | None = None


class Spec(_Model):
    """The whole access spec."""

    version: int = 1
    naming: Naming = Field(default_factory=Naming)
    policies: Policies = Field(default_factory=Policies)
    platforms: dict[str, Platform]
    schemas: list[SchemaSpec] = Field(default_factory=list)
    service_accounts: list[ServiceAccount] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_references(self) -> Spec:
        envs = set(self.naming.envs)
        problems: list[str] = []
        if self.version != 1:
            problems.append(f"unsupported spec version {self.version}; this release reads version 1")
        for env in self.policies.prod_envs:
            if env not in envs:
                problems.append(f"policies.prod_envs names '{env}', which is not in naming.envs")
        for pname, platform in self.platforms.items():
            for env in list(platform.env_options) + list(platform.connections):
                if env not in envs:
                    problems.append(f"platform '{pname}' configures unknown environment '{env}'")
        seen: set[tuple[str, str]] = set()
        for schema in self.schemas:
            for pname in schema.platforms:
                if pname not in self.platforms:
                    problems.append(f"schema '{schema.name}' uses unknown platform '{pname}'")
                key = (pname, schema.name.lower())
                if key in seen:
                    problems.append(f"schema '{schema.name}' is declared twice for platform '{pname}'")
                seen.add(key)
            for env in schema.envs or []:
                if env not in envs:
                    problems.append(f"schema '{schema.name}' uses unknown environment '{env}'")
        for sa in self.service_accounts:
            if sa.platform not in self.platforms:
                problems.append(f"service account '{sa.name}' uses unknown platform '{sa.platform}'")
            for sname in sa.schemas:
                if (sa.platform, sname.lower()) not in seen:
                    problems.append(
                        f"service account '{sa.name}' refers to schema '{sname}', "
                        f"which is not declared for platform '{sa.platform}'"
                    )
            for env in sa.envs or []:
                if env not in envs:
                    problems.append(f"service account '{sa.name}' uses unknown environment '{env}'")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def find_schema(self, platform: str, name: str) -> SchemaSpec:
        for s in self.schemas:
            if s.name.lower() == name.lower() and platform in s.platforms:
                return s
        raise KeyError(f"{platform}:{name}")


def _format_validation_error(err: ValidationError) -> str:
    lines = []
    for e in err.errors():
        where = ".".join(str(p) for p in e["loc"]) or "spec"
        msg = e["msg"].removeprefix("Value error, ")
        for part in msg.split("; "):
            lines.append(f"  - {where}: {part}")
    return "\n".join(lines)


def parse_spec(data: Any, source: str = "spec") -> Spec:
    """Validate an already-loaded mapping as a spec."""
    if not isinstance(data, dict):
        raise SpecError(f"{source}: expected a mapping at the top level")
    try:
        spec = Spec.model_validate(data)
    except ValidationError as err:
        raise SpecError(f"{source} is not valid:\n{_format_validation_error(err)}") from None

    from schemagrants.adapters import available_adapters

    known = available_adapters()
    for pname, platform in spec.platforms.items():
        if platform.adapter not in known:
            raise SpecError(
                f"{source}: platform '{pname}' uses adapter '{platform.adapter}'; "
                f"available adapters: {', '.join(sorted(known))}"
            )
    return spec


def load_spec(path: str | Path) -> Spec:
    """Read and validate a spec file."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as err:
        raise SpecError(f"cannot read {p}: {err.strerror}") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise SpecError(f"{p} is not valid YAML: {err}") from None
    return parse_spec(data, source=str(p))
