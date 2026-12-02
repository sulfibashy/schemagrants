from __future__ import annotations

import pytest

from schemagrants.core import Access
from schemagrants.naming import group_name, group_pattern, strip_domain
from schemagrants.spec import Naming, SpecError, load_spec


def test_example_spec_loads(example_spec):
    assert set(example_spec.platforms) == {"warehouse", "lakehouse"}
    assert [s.name for s in example_spec.schemas] == ["CRM", "PAYMENTS", "DA_DP_SALES"]


def test_unknown_platform_is_reported(make_spec, example_data):
    example_data["schemas"][0]["platforms"] = ["nowhere"]
    with pytest.raises(SpecError, match="unknown platform 'nowhere'"):
        make_spec(example_data)


def test_service_account_must_point_at_declared_schema(make_spec, example_data):
    example_data["service_accounts"][0]["schemas"] = ["MISSING"]
    with pytest.raises(SpecError, match="schema 'MISSING'"):
        make_spec(example_data)


def test_unknown_adapter_is_reported(make_spec, example_data):
    example_data["platforms"]["warehouse"]["adapter"] = "oracle9i"
    with pytest.raises(SpecError, match="adapter 'oracle9i'"):
        make_spec(example_data)


def test_template_needs_schema_env_and_access():
    with pytest.raises(ValueError, match=r"\{env\}"):
        Naming(group="{platform}-{schema}-{access}")


def test_template_rejects_unknown_fields():
    with pytest.raises(ValueError, match="unknown fields"):
        Naming(group="{team}-{schema}-{env}-{access}")


def test_extra_keys_are_rejected(make_spec, example_data):
    example_data["schemas"][0]["ownr"] = "typo"
    with pytest.raises(SpecError, match="ownr"):
        make_spec(example_data)


def test_missing_file(tmp_path):
    with pytest.raises(SpecError, match="cannot read"):
        load_spec(tmp_path / "nope.yml")


def test_group_name_follows_template():
    n = Naming()
    assert (
        group_name(n, platform="warehouse", schema="crm", env="prod", access=Access.READER) == "WAREHOUSE-CRM-PR-READER"
    )
    n2 = Naming(case="lower", platform_codes={"warehouse": "daco"})
    assert (
        group_name(n2, platform="warehouse", schema="CRM", env="nonprod", access=Access.WRITER) == "daco-crm-np-writer"
    )


def test_group_pattern_matches_only_generated_shapes():
    pat = group_pattern(Naming())
    assert pat.match("WAREHOUSE-CRM-PR-READER")
    assert pat.match("warehouse-crm-np-writer")
    assert not pat.match("WAREHOUSE-CRM-QA-READER")
    assert not pat.match("someone@example.com")


def test_strip_domain():
    assert strip_domain("CORP\\GROUP-A") == "GROUP-A"
    assert strip_domain("group-a") == "group-a"
