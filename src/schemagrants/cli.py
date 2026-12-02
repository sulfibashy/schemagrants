"""Command line interface: ``schemagrants <command>``."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table

from schemagrants import __version__
from schemagrants.adapters import AdapterError, available_adapters, create_adapter, get_adapter_class
from schemagrants.adapters.base import Adapter
from schemagrants.desired import build_bindings
from schemagrants.planner import Plan, make_plan
from schemagrants.policy import check, has_errors
from schemagrants.report import access_rows, render_rows
from schemagrants.spec import Spec, SpecError, load_spec
from schemagrants.templates import STARTER_SPEC

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Schema-based access control as code: one reader and one writer group per schema, on any data platform.",
)
console = Console()
err = Console(stderr=True)

SpecArg = Annotated[Path, typer.Argument(help="Path to the access spec (YAML).")]
PlatformOpt = Annotated[str, typer.Option("--platform", "-p", help="Platform name from the spec.")]
EnvOpt = Annotated[str, typer.Option("--env", "-e", help="Environment name from naming.envs.")]
PlatformFilter = Annotated[Optional[str], typer.Option("--platform", "-p", help="Only this platform.")]
EnvFilter = Annotated[Optional[str], typer.Option("--env", "-e", help="Only this environment.")]


def _version(value: bool) -> None:
    if value:
        console.print(f"schemagrants {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version and exit.")
    ] = False,
) -> None:
    pass


# --- helpers -----------------------------------------------------------------


def _load(path: Path, *, enforce_policy: bool = True) -> Spec:
    try:
        spec = load_spec(path)
    except (SpecError, AdapterError) as e:
        err.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1) from None
    if enforce_policy:
        findings = check(spec)
        if has_errors(findings):
            for f in findings:
                if f.level == "error":
                    err.print(f"[red]{f.code}[/red] {f.message}")
            err.print("[red]The spec breaks policy; run 'schemagrants validate' for details.[/red]")
            raise typer.Exit(1)
    return spec


def _check_target(spec: Spec, platform: str, env: str) -> None:
    if platform not in spec.platforms:
        err.print(f"[red]error:[/red] unknown platform '{platform}'; spec has: {', '.join(spec.platforms)}")
        raise typer.Exit(1)
    if env not in spec.naming.envs:
        err.print(f"[red]error:[/red] unknown environment '{env}'; spec has: {', '.join(spec.naming.envs)}")
        raise typer.Exit(1)


def connection_prefix(spec: Spec, platform: str, env: str) -> str:
    configured = spec.platforms[platform].connections.get(env)
    if configured:
        return configured
    return re.sub(r"[^A-Z0-9]+", "_", f"SG_{platform}_{env}".upper())


def _build_plan(spec: Spec, platform: str, env: str, *, offline: bool, prune: bool) -> tuple[Plan, Adapter]:
    _check_target(spec, platform, env)
    adapter = create_adapter(spec, platform, env)
    actual = None
    if not offline and adapter.supports_fetch:
        prefix = connection_prefix(spec, platform, env)
        try:
            conn = adapter.connect(prefix)
            try:
                actual = adapter.fetch_grants(conn, build_bindings(spec, platform=platform, env=env))
            finally:
                conn.close()
        except AdapterError as e:
            err.print(f"[red]error:[/red] {e}")
            err.print("Use --offline to print the full script without connecting.")
            raise typer.Exit(1) from None
        for w in adapter.warnings:
            err.print(f"[yellow]warning:[/yellow] {w}")
    elif not adapter.supports_fetch and not offline:
        err.print(
            f"[yellow]note:[/yellow] the {adapter.name} adapter cannot read current grants yet; "
            "showing the full idempotent script."
        )
    return make_plan(spec, platform, env, adapter, actual, prune=prune), adapter


def _summary(plan: Plan) -> None:
    title = f"{plan.platform} / {plan.env}"
    if not plan.state_known:
        console.print(f"[bold]{title}[/bold]: {len(plan.to_grant)} grants (full script, current state not read)")
        return
    console.print(
        f"[bold]{title}[/bold]: [green]{len(plan.to_grant)} to grant[/green], "
        f"[red]{len(plan.to_revoke)} to revoke[/red], "
        f"[yellow]{len(plan.unmanaged)} unmanaged[/yellow]"
    )
    for g in plan.to_grant:
        console.print(f"  [green]+[/green] {g.describe()}")
    for g in plan.to_revoke:
        console.print(f"  [red]-[/red] {g.describe()}")
    if plan.unmanaged and not plan.pruned:
        console.print("  [yellow]Grants on managed schemas that the spec does not know about:[/yellow]")
        for g in plan.unmanaged:
            console.print(f"  [yellow]?[/yellow] {g.describe()}")
        console.print("  Run with --prune to revoke them.")


# --- commands ----------------------------------------------------------------


@app.command()
def init(
    path: Annotated[Path, typer.Argument(help="Where to write the starter spec.")] = Path("access.yml"),
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing file.")] = False,
) -> None:
    """Write a starter spec to edit."""
    if path.exists() and not force:
        err.print(f"[red]error:[/red] {path} exists; use --force to overwrite")
        raise typer.Exit(1)
    path.write_text(STARTER_SPEC, encoding="utf-8")
    console.print(f"Wrote {path}. Next: schemagrants validate {path}")


@app.command()
def validate(spec_path: SpecArg) -> None:
    """Check the spec: structure, references, naming and policies."""
    spec = _load(spec_path, enforce_policy=False)
    findings = check(spec)
    for f in findings:
        colour = "red" if f.level == "error" else "yellow"
        console.print(f"[{colour}]{f.level} {f.code}[/{colour}] {f.message}")
    if has_errors(findings):
        raise typer.Exit(1)
    groups = {r["principal"] for r in access_rows(spec) if r["kind"] == "group"}
    console.print(
        f"[green]OK[/green]: {len(spec.schemas)} schemas, {len(spec.platforms)} platforms, "
        f"{len(groups)} groups, {len(spec.service_accounts)} service accounts"
    )


@app.command()
def groups(
    spec_path: SpecArg,
    platform: PlatformFilter = None,
    env: EnvFilter = None,
    fmt: Annotated[str, typer.Option("--format", "-f", help="table, csv, json or markdown.")] = "table",
) -> None:
    """List the directory groups to create in your identity tool, with their approvers."""
    spec = _load(spec_path)
    rows = [r for r in access_rows(spec, platform, env) if r["kind"] == "group"]
    cols = ["principal", "platform", "env", "schema", "access", "owner", "approved_by"]
    _print_rows(rows, fmt, cols)


@app.command()
def report(
    spec_path: SpecArg,
    platform: PlatformFilter = None,
    env: EnvFilter = None,
    fmt: Annotated[str, typer.Option("--format", "-f", help="table, csv, json or markdown.")] = "table",
) -> None:
    """Show the full access matrix: schema, groups, service accounts, owner and approver."""
    spec = _load(spec_path)
    _print_rows(access_rows(spec, platform, env), fmt)


def _print_rows(rows: list[dict[str, str]], fmt: str, columns: list[str] | None = None) -> None:
    if fmt == "table":
        cols = columns or (list(rows[0]) if rows else [])
        table = Table(show_lines=False)
        for c in cols:
            table.add_column(c)
        for r in rows:
            table.add_row(*(r[c] for c in cols))
        console.print(table)
        return
    try:
        typer.echo(render_rows(rows, fmt, columns), nl=False)
    except ValueError as e:
        err.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1) from None


@app.command()
def plan(
    spec_path: SpecArg,
    platform: PlatformOpt,
    env: EnvOpt,
    offline: Annotated[
        bool, typer.Option("--offline", help="Do not connect; print the full idempotent script.")
    ] = False,
    prune: Annotated[
        bool, typer.Option("--prune", help="Also revoke grants on managed schemas that the spec does not know about.")
    ] = False,
    out: Annotated[Optional[Path], typer.Option("--out", "-o", help="Write the SQL to this file.")] = None,
) -> None:
    """Show what apply would change, and the SQL it would run."""
    spec = _load(spec_path)
    try:
        result, adapter = _build_plan(spec, platform, env, offline=offline, prune=prune)
        sql = result.statements(adapter)
    except AdapterError as e:
        err.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1) from None
    _summary(result)
    if out:
        out.write_text("\n".join(sql) + ("\n" if sql else ""), encoding="utf-8")
        console.print(f"Wrote {len(sql)} statements to {out}")
    elif sql:
        console.print()
        for s in sql:
            typer.echo(s)
    else:
        console.print("Nothing to change.")


@app.command()
def apply(
    spec_path: SpecArg,
    platform: PlatformOpt,
    env: EnvOpt,
    prune: Annotated[
        bool, typer.Option("--prune", help="Also revoke grants on managed schemas that the spec does not know about.")
    ] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Make the platform match the spec."""
    spec = _load(spec_path)
    try:
        result, adapter = _build_plan(spec, platform, env, offline=False, prune=prune)
        sql = result.statements(adapter)
    except AdapterError as e:
        err.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1) from None
    _summary(result)
    if not sql or (result.state_known and not result.has_changes):
        console.print("Nothing to change.")
        return
    if not yes and not typer.confirm(f"Run {len(sql)} statements on {platform} / {env}?"):
        raise typer.Exit(1)
    try:
        conn = adapter.connect(connection_prefix(spec, platform, env))
    except AdapterError as e:
        err.print(f"[red]error:[/red] {e}")
        raise typer.Exit(1) from None
    done = 0
    try:
        for s in sql:
            try:
                conn.execute(s)
            except Exception as e:
                err.print(f"[red]failed after {done} of {len(sql)} statements[/red]\n  {s}\n  {e}")
                raise typer.Exit(1) from None
            done += 1
    finally:
        conn.close()
    console.print(f"[green]Applied {done} statements.[/green]")


@app.command()
def drift(spec_path: SpecArg, platform: PlatformOpt, env: EnvOpt) -> None:
    """Exit 2 when the platform differs from the spec. Useful as a scheduled check."""
    spec = _load(spec_path)
    _check_target(spec, platform, env)
    if not get_adapter_class(spec.platforms[platform].adapter).supports_fetch:
        err.print(f"[red]error:[/red] the {spec.platforms[platform].adapter} adapter cannot read current grants yet")
        raise typer.Exit(1)
    result, _ = _build_plan(spec, platform, env, offline=False, prune=False)
    _summary(result)
    if result.has_drift:
        raise typer.Exit(2)
    console.print("[green]No drift.[/green]")


@app.command()
def adapters() -> None:
    """List the available platform adapters."""
    table = Table()
    for c in ("adapter", "status", "reads current grants", "source"):
        table.add_column(c)
    for name, target in sorted(available_adapters().items()):
        try:
            cls = get_adapter_class(name)
            table.add_row(name, cls.status, "yes" if cls.supports_fetch else "no (script only)", target)
        except Exception as e:
            table.add_row(name, "broken", "-", f"{target}: {e}")
    console.print(table)


if __name__ == "__main__":
    app()
