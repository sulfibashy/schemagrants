from __future__ import annotations

import csv
import io
import json

import pytest
from typer.testing import CliRunner

from schemagrants import __version__
from schemagrants.adapters import AdapterError
from schemagrants.adapters.sqlserver import SqlServerAdapter
from schemagrants.cli import app, connection_prefix
from tests.conftest import FakeConnection

runner = CliRunner()


def run(*args):
    return runner.invoke(app, [str(a) for a in args])


def test_version():
    r = run("--version")
    assert r.exit_code == 0 and __version__ in r.output


def test_init_then_validate(tmp_path):
    path = tmp_path / "access.yml"
    assert run("init", path).exit_code == 0
    r = run("validate", path)
    assert r.exit_code == 0, r.output
    assert "OK" in r.output
    assert run("init", path).exit_code == 1  # refuses to overwrite


def test_validate_reports_policy_errors(tmp_path, example_path):
    bad = tmp_path / "bad.yml"
    bad.write_text(example_path.read_text().replace("    owner: crm-source-team\n", ""), encoding="utf-8")
    r = run("validate", bad)
    assert r.exit_code == 1
    assert "SG001" in r.output


def test_groups_csv(example_path):
    r = run("groups", example_path, "--platform", "warehouse", "--env", "prod", "--format", "csv")
    assert r.exit_code == 0, r.output
    rows = list(csv.DictReader(io.StringIO(r.output)))
    names = {row["principal"] for row in rows}
    assert "WAREHOUSE-CRM-PR-READER" in names
    assert not any(n.endswith("-PR-WRITER") for n in names)
    crm = next(row for row in rows if row["principal"] == "WAREHOUSE-CRM-PR-READER")
    assert crm["approved_by"] == "requester's team + crm-source-team"


def test_report_json(example_path):
    r = run("report", example_path, "--format", "json")
    data = json.loads(r.output)
    assert any(row["kind"] == "service_account" and row["approved_by"].startswith("code change") for row in data)


def test_plan_offline_writes_sql(tmp_path, example_path):
    out = tmp_path / "prod.sql"
    r = run("plan", example_path, "-p", "warehouse", "-e", "prod", "--offline", "--out", out)
    assert r.exit_code == 0, r.output
    sql = out.read_text()
    assert "CREATE LOGIN [CORP\\WAREHOUSE-CRM-PR-READER] FROM WINDOWS" in sql
    assert "GRANT SELECT ON SCHEMA::[DA_DP_SALES] TO [da_dp_sales_reader]" in sql


def test_plan_unknown_platform(example_path):
    r = run("plan", example_path, "-p", "nope", "-e", "prod", "--offline")
    assert r.exit_code == 1


def test_plan_without_connection_explains(example_path, monkeypatch):
    def refuse(self, prefix):
        raise AdapterError(f"environment variable {prefix}_ODBC is not set")

    monkeypatch.setattr(SqlServerAdapter, "connect", refuse)
    r = run("plan", example_path, "-p", "warehouse", "-e", "prod")
    assert r.exit_code == 1
    assert "SG_WAREHOUSE_PROD_ODBC" in r.output
    assert "--offline" in r.output


def test_apply_runs_missing_grants(example_path, monkeypatch):
    conn = FakeConnection()  # empty platform: everything is missing
    monkeypatch.setattr(SqlServerAdapter, "connect", lambda self, prefix: conn)
    r = run("apply", example_path, "-p", "warehouse", "-e", "prod", "--yes")
    assert r.exit_code == 0, r.output
    assert any("GRANT SELECT ON SCHEMA::[CRM] TO [crm_reader]" in s for s in conn.executed)
    assert conn.closed


def test_drift_exit_code(example_path, monkeypatch):
    monkeypatch.setattr(SqlServerAdapter, "connect", lambda self, prefix: FakeConnection())
    r = run("drift", example_path, "-p", "warehouse", "-e", "prod")
    assert r.exit_code == 2


def test_adapters_command():
    r = run("adapters")
    assert r.exit_code == 0 and "unity_catalog" in r.output


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [("warehouse", "prod", "SG_WAREHOUSE_PROD"), ("other-x", "non prod", "SG_OTHER_X_NON_PROD")],
)
def test_connection_prefix(example_spec, platform, env, expected):
    if platform not in example_spec.platforms:
        example_spec.platforms[platform] = example_spec.platforms["warehouse"].model_copy(update={"connections": {}})
    assert connection_prefix(example_spec, platform, env) == expected
