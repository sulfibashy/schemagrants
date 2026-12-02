from __future__ import annotations

import pytest

from schemagrants.adapters import AdapterError, available_adapters, get_adapter_class
from schemagrants.adapters.postgres import PostgresAdapter
from schemagrants.adapters.snowflake import SnowflakeAdapter
from schemagrants.adapters.sqlserver import SqlServerAdapter
from schemagrants.adapters.unity_catalog import UnityCatalogAdapter
from schemagrants.core import Access, Binding, Grant, PrincipalKind
from tests.conftest import FakeConnection


def binding(
    access=Access.READER, kind=PrincipalKind.GROUP, principal="WH-CRM-PR-READER", container="STD", schema="CRM"
):
    return Binding("wh", "prod", schema, access, principal, kind, container=container)


def test_registry_lists_builtins():
    assert {"sqlserver", "unity_catalog", "postgres", "snowflake"} <= set(available_adapters())
    with pytest.raises(AdapterError, match="unknown adapter"):
        get_adapter_class("nope")


# --- SQL Server ----------------------------------------------------------------


def test_sqlserver_reader_grants_go_to_schema_role():
    a = SqlServerAdapter({"domain": "CORP"})
    grants = a.grants_for(binding())
    assert Grant("crm_reader", "SELECT", "SCHEMA", "STD.CRM") in grants
    assert Grant("CORP\\WH-CRM-PR-READER", "MEMBER", "ROLE", "STD.crm_reader") in grants
    assert not any(g.object_type == "DATABASE" for g in grants)


def test_sqlserver_writer_gets_create_table():
    a = SqlServerAdapter()
    grants = a.grants_for(binding(Access.WRITER, principal="WH-CRM-NP-WRITER"))
    assert Grant("crm_writer", "CREATE TABLE", "DATABASE", "STD") in grants
    assert Grant("crm_writer", "INSERT", "SCHEMA", "STD.CRM") in grants


def test_sqlserver_sql_is_idempotent_and_quoted():
    a = SqlServerAdapter({"domain": "CORP"})
    setup = a.setup_sql(binding())
    assert any("CREATE ROLE [crm_reader]" in s and "IF NOT EXISTS" in s for s in setup)
    assert any("CREATE LOGIN [CORP\\WH-CRM-PR-READER] FROM WINDOWS" in s for s in setup)
    assert a.grant_sql(Grant("crm_reader", "SELECT", "SCHEMA", "STD.CRM")) == [
        "USE [STD]; GRANT SELECT ON SCHEMA::[CRM] TO [crm_reader];"
    ]
    assert a.revoke_sql(Grant("x]y", "MEMBER", "ROLE", "STD.crm_reader")) == [
        "USE [STD]; ALTER ROLE [crm_reader] DROP MEMBER [x]]y];"
    ]


def test_sqlserver_sql_auth_service_account_gets_no_login():
    a = SqlServerAdapter()
    setup = a.setup_sql(binding(kind=PrincipalKind.SERVICE_ACCOUNT, principal="svc_sql"))
    assert not any("CREATE LOGIN" in s for s in setup)


def test_sqlserver_fetch_reads_permissions_and_members():
    conn = FakeConnection(
        [
            (
                "database_permissions",
                [("crm_reader", "SELECT", "SCHEMA", "CRM"), ("crm_writer", "CREATE TABLE", "DATABASE", None)],
            ),
            ("database_role_members", [("crm_reader", "CORP\\WH-CRM-PR-READER")]),
        ]
    )
    got = SqlServerAdapter().fetch_grants(conn, [binding()])
    assert got == {
        Grant("crm_reader", "SELECT", "SCHEMA", "STD.CRM"),
        Grant("crm_writer", "CREATE TABLE", "DATABASE", "STD"),
        Grant("CORP\\WH-CRM-PR-READER", "MEMBER", "ROLE", "STD.crm_reader"),
    }


def test_missing_container_is_explained():
    with pytest.raises(AdapterError, match="'database' option"):
        SqlServerAdapter().grants_for(binding(container=None))


# --- Unity Catalog -------------------------------------------------------------


def test_unity_catalog_grants_and_sql():
    a = UnityCatalogAdapter()
    grants = a.grants_for(binding(container="bronze", principal="LH-CRM-PR-READER"))
    assert Grant("LH-CRM-PR-READER", "USE CATALOG", "CATALOG", "bronze") in grants
    assert Grant("LH-CRM-PR-READER", "SELECT", "SCHEMA", "bronze.CRM") in grants
    assert a.grant_sql(Grant("LH-CRM-PR-READER", "SELECT", "SCHEMA", "bronze.CRM")) == [
        "GRANT SELECT ON SCHEMA `bronze`.`CRM` TO `LH-CRM-PR-READER`;"
    ]


def test_unity_catalog_fetch_ignores_inherited_rows():
    conn = FakeConnection(
        [
            (
                "ON SCHEMA",
                [
                    ("LH-CRM-PR-READER", "SELECT", "SCHEMA", "bronze.crm"),
                    ("admins", "USE CATALOG", "CATALOG", "bronze"),  # inherited from the catalog
                ],
            ),
            ("ON CATALOG", [("LH-CRM-PR-READER", "USE CATALOG", "CATALOG", "bronze")]),
        ]
    )
    got = UnityCatalogAdapter().fetch_grants(conn, [binding(container="bronze", principal="LH-CRM-PR-READER")])
    assert got == {
        Grant("LH-CRM-PR-READER", "SELECT", "SCHEMA", "bronze.CRM"),
        Grant("LH-CRM-PR-READER", "USE CATALOG", "CATALOG", "bronze"),
    }


def test_unity_catalog_fetch_warns_when_schema_missing():
    class Failing(FakeConnection):
        def query(self, sql):
            if "ON SCHEMA" in sql:
                raise RuntimeError("SCHEMA_NOT_FOUND")
            return []

    a = UnityCatalogAdapter()
    a.fetch_grants(Failing(), [binding(container="bronze")])
    assert any("SCHEMA_NOT_FOUND" in w for w in a.warnings)


# --- Postgres & Snowflake --------------------------------------------------------


def test_postgres_covers_future_tables():
    a = PostgresAdapter({"default_privileges_for": "etl_owner"})
    grants = a.grants_for(binding(principal="WH-CRM-PR-READER", container="dw", schema="crm"))
    sql = [s for g in grants for s in a.grant_sql(g)]
    assert 'GRANT USAGE ON SCHEMA crm TO "WH-CRM-PR-READER";' in sql
    assert 'GRANT SELECT ON ALL TABLES IN SCHEMA crm TO "WH-CRM-PR-READER";' in sql
    assert (
        'ALTER DEFAULT PRIVILEGES FOR ROLE etl_owner IN SCHEMA crm GRANT SELECT ON TABLES TO "WH-CRM-PR-READER";' in sql
    )
    assert "CREATE ROLE" in a.setup_sql(binding())[0]


def test_snowflake_grants_to_roles_with_future_grants():
    a = SnowflakeAdapter()
    grants = a.grants_for(binding(Access.WRITER, principal="WH_CRM_NP_WRITER", container="ANALYTICS"))
    sql = [s for g in grants for s in a.grant_sql(g)]
    assert "GRANT USAGE ON DATABASE ANALYTICS TO ROLE WH_CRM_NP_WRITER;" in sql
    assert "GRANT INSERT ON FUTURE TABLES IN SCHEMA ANALYTICS.CRM TO ROLE WH_CRM_NP_WRITER;" in sql
    assert "GRANT CREATE TABLE ON SCHEMA ANALYTICS.CRM TO ROLE WH_CRM_NP_WRITER;" in sql
    assert a.setup_sql(binding(principal="A-B"))[0] == 'CREATE ROLE IF NOT EXISTS "A-B";'


def test_render_only_adapters_say_so():
    with pytest.raises(AdapterError, match="cannot read current grants"):
        PostgresAdapter().fetch_grants(FakeConnection(), [])
