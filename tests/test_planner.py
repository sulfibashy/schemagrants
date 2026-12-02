from __future__ import annotations

from schemagrants.adapters import create_adapter
from schemagrants.core import Grant
from schemagrants.planner import desired_grants, make_plan


def _desired(spec, platform="warehouse", env="prod"):
    from schemagrants.desired import build_bindings

    adapter = create_adapter(spec, platform, env)
    grants, _ = desired_grants(adapter, build_bindings(spec, platform=platform, env=env))
    return adapter, set(grants)


def test_unknown_state_gives_full_script(example_spec):
    adapter = create_adapter(example_spec, "warehouse", "prod")
    plan = make_plan(example_spec, "warehouse", "prod", adapter, None)
    assert not plan.state_known
    sql = plan.statements(adapter)
    assert sql[0].startswith("USE [") and "CREATE ROLE" in sql[0]
    assert any("GRANT SELECT ON SCHEMA::[CRM] TO [crm_reader]" in s for s in sql)
    assert not plan.to_revoke


def test_in_sync_means_no_changes(example_spec):
    adapter, desired = _desired(example_spec)
    plan = make_plan(example_spec, "warehouse", "prod", adapter, desired)
    assert not plan.has_changes and not plan.has_drift
    assert plan.statements(adapter) == []


def test_comparison_ignores_case_on_sql_server(example_spec):
    adapter, desired = _desired(example_spec)
    shouty = {Grant(g.principal.upper(), g.privilege.lower(), g.object_type, g.object_name.upper()) for g in desired}
    plan = make_plan(example_spec, "warehouse", "prod", adapter, shouty)
    assert not plan.has_changes


def test_missing_grant_is_added(example_spec):
    adapter, desired = _desired(example_spec)
    missing = Grant("crm_reader", "SELECT", "SCHEMA", "STANDARDISED.CRM")
    plan = make_plan(example_spec, "warehouse", "prod", adapter, desired - {missing})
    assert plan.to_grant == [missing]
    assert plan.statements(adapter)[-1] == "USE [STANDARDISED]; GRANT SELECT ON SCHEMA::[CRM] TO [crm_reader];"


def test_stale_managed_grant_is_revoked(example_spec):
    adapter, desired = _desired(example_spec)
    # A writer group in PROD is not allowed by policy, so its membership is stale.
    stale = Grant("CORP\\WAREHOUSE-CRM-PR-WRITER", "MEMBER", "ROLE", "STANDARDISED.crm_writer")
    plan = make_plan(example_spec, "warehouse", "prod", adapter, desired | {stale})
    assert plan.to_revoke == [stale]
    assert plan.unmanaged == []


def test_hand_made_grant_is_unmanaged_until_prune(example_spec):
    adapter, desired = _desired(example_spec)
    manual = Grant("CORP\\jane.doe", "MEMBER", "ROLE", "STANDARDISED.crm_reader")
    legacy = Grant("usecase_x_reader", "SELECT", "SCHEMA", "STANDARDISED.CRM")
    plan = make_plan(example_spec, "warehouse", "prod", adapter, desired | {manual, legacy})
    assert plan.to_revoke == []
    assert set(plan.unmanaged) == {manual, legacy}
    pruned = make_plan(example_spec, "warehouse", "prod", adapter, desired | {manual, legacy}, prune=True)
    assert set(pruned.to_revoke) == {manual, legacy}


def test_grants_outside_managed_schemas_are_never_touched(example_spec):
    adapter, desired = _desired(example_spec)
    other = Grant("someone", "SELECT", "SCHEMA", "STANDARDISED.HR")
    plan = make_plan(example_spec, "warehouse", "prod", adapter, desired | {other}, prune=True)
    assert other not in plan.to_revoke and other not in plan.unmanaged


def test_unity_catalog_stale_catalog_grant_for_managed_group(example_spec):
    adapter, desired = _desired(example_spec, platform="lakehouse")
    stale = Grant("LAKEHOUSE-OLD-PR-READER", "USE CATALOG", "CATALOG", "bronze")
    unrelated = Grant("data-admins", "USE CATALOG", "CATALOG", "bronze")
    plan = make_plan(example_spec, "lakehouse", "prod", adapter, desired | {stale, unrelated}, prune=True)
    assert plan.to_revoke == [stale]
