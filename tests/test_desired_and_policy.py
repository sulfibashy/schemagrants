from __future__ import annotations

from schemagrants.core import Access, PrincipalKind
from schemagrants.desired import build_bindings
from schemagrants.policy import check, has_errors


def test_no_people_writer_group_in_prod(example_spec):
    prod = build_bindings(example_spec, platform="warehouse", env="prod")
    group_writers = [b for b in prod if b.kind is PrincipalKind.GROUP and b.access is Access.WRITER]
    assert group_writers == []
    nonprod = build_bindings(example_spec, platform="warehouse", env="nonprod")
    assert any(b.principal == "WAREHOUSE-CRM-NP-WRITER" for b in nonprod)


def test_people_write_in_prod_when_allowed(make_spec, example_data):
    example_data["policies"]["people_write_in_prod"] = True
    spec = make_spec(example_data)
    prod = build_bindings(spec, platform="warehouse", env="prod")
    assert any(b.principal == "WAREHOUSE-CRM-PR-WRITER" for b in prod)


def test_service_accounts_and_env_filters(example_spec):
    nonprod = build_bindings(example_spec, platform="warehouse", env="nonprod")
    assert not any(b.principal == "CORP\\svc_powerbi_sales" for b in nonprod)
    prod = build_bindings(example_spec, platform="warehouse", env="prod")
    sa = [b for b in prod if b.kind is PrincipalKind.SERVICE_ACCOUNT]
    assert {(b.principal, b.schema) for b in sa} == {
        ("CORP\\svc_ingestion", "CRM"),
        ("CORP\\svc_ingestion", "PAYMENTS"),
        ("CORP\\svc_airflow_sales", "DA_DP_SALES"),
        ("CORP\\svc_powerbi_sales", "DA_DP_SALES"),
    }


def test_container_comes_from_schema_env_or_platform(example_spec):
    wh = build_bindings(example_spec, platform="warehouse", env="prod")
    assert {b.container for b in wh if b.schema == "DA_DP_SALES"} == {"SALES_TRUSTED"}
    assert {b.container for b in wh if b.schema == "CRM"} == {"STANDARDISED"}
    lh_np = build_bindings(example_spec, platform="lakehouse", env="nonprod")
    assert {b.container for b in lh_np} == {"bronze_dev"}


def test_example_passes_policy(example_spec):
    assert not has_errors(check(example_spec))


def test_missing_owner_is_an_error(make_spec, example_data):
    del example_data["schemas"][0]["owner"]
    findings = check(make_spec(example_data))
    assert any(f.code == "SG001" and "CRM" in f.message for f in findings)


def test_long_and_duplicate_names(make_spec, example_data):
    example_data["naming"]["max_length"] = 10
    example_data["naming"]["group"] = "{schema}-{env}-{access}"
    codes = {f.code for f in check(make_spec(example_data))}
    assert "SG002" in codes  # too long
    assert "SG004" in codes  # CRM exists on two platforms without {platform}


def test_service_account_that_looks_like_a_group(make_spec, example_data):
    example_data["service_accounts"][0]["name"] = "CORP\\TEAM-READER"
    findings = check(make_spec(example_data))
    assert any(f.code == "SG006" for f in findings)
