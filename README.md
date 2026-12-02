# schemagrants

[![CI](https://github.com/sulfibashy/schemagrants/actions/workflows/ci.yml/badge.svg)](https://github.com/sulfibashy/schemagrants/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/schemagrants.svg)](https://pypi.org/project/schemagrants/)
[![Python](https://img.shields.io/pypi/pyversions/schemagrants.svg)](https://pypi.org/project/schemagrants/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/sulfibashy/schemagrants/blob/main/LICENSE)

**Schema-based access control as code, for any data platform.**
Docs: https://sulfibashy.github.io/schemagrants/

Every schema gets one **reader** group and one **writer** group per environment.
People get access by joining a group in your identity tool (IDAM, Entra ID, Okta),
approved by whoever owns the data. The database only has to know about the groups,
and it learns about them once, when the schema is created.

`schemagrants` keeps that model in one YAML file and makes every platform match it:
SQL Server, Databricks Unity Catalog, Postgres and Snowflake today, more through plugins.

```text
access.yml ──► validate ──► plan ──► apply
   │            naming,      what      idempotent SQL,
   │            owners,      changes   only what's missing
   │            policies
   └──► groups / report: the groups to create in IDAM, and who approves each
```

## Why

When access is written into code per user or per use case, every new team means a
code change and a deployment, deployments can reset access and break jobs, and the
only answer to "who can read this?" is buried in repositories. With one reader and
one writer group per schema:

- **Onboarding a team needs no code.** They order the schema's group; their own team
  and the data owner approve.
- **Code changes follow new sources and new service accounts**, not new people or use cases.
- **Owners decide.** Source system teams approve source data; data product teams
  approve their products.
- **Deployments don't break access.** `plan` shows the exact diff, and nothing outside
  the spec is touched.

## Install

```bash
pip install schemagrants                    # core + CLI
pip install "schemagrants[sqlserver]"       # + pyodbc
pip install "schemagrants[databricks]"      # + databricks-sql-connector
pip install "schemagrants[all]"             # every driver
```

Python 3.10 or newer.

## Quick start

```bash
schemagrants init access.yml        # starter spec
schemagrants validate access.yml    # structure, naming and policy checks
schemagrants groups access.yml -f csv > groups.csv   # hand this to your IDAM team
schemagrants plan access.yml -p warehouse -e prod --offline   # full SQL script, no connection
schemagrants plan access.yml -p warehouse -e prod             # diff against the live database
schemagrants apply access.yml -p warehouse -e prod            # make it so
schemagrants drift access.yml -p warehouse -e prod            # exit code 2 on drift (for schedules)
```

## The spec

```yaml
version: 1

naming:
  group: "{platform}-{schema}-{env}-{access}"   # -> WAREHOUSE-CRM-PR-READER
  case: upper                                   # upper | lower | preserve
  envs: {prod: PR, nonprod: NP}
  access: {reader: READER, writer: WRITER}
  platform_codes: {warehouse: DACO}             # optional: shorter codes in names
  max_length: 64

policies:
  people_write_in_prod: false   # no writer group in PROD: only service accounts write there
  require_owner: true           # every schema needs an owner who approves access
  prod_envs: [prod]

platforms:
  warehouse:
    adapter: sqlserver
    options: {database: STANDARDISED, domain: CORP}
    connections: {prod: SG_WAREHOUSE_PROD, nonprod: SG_WAREHOUSE_NP}
  lakehouse:
    adapter: unity_catalog
    options: {catalog: bronze}
    env_options: {nonprod: {catalog: bronze_dev}}

schemas:
  - name: CRM                      # source data: the source team owns it
    layer: bronze
    owner: crm-source-team
    platforms: [warehouse, lakehouse]
  - name: DA_DP_SALES              # data product: the product team owns it
    layer: gold
    owner: sales-data-product-team
    platforms: [warehouse]
    options: {database: SALES_TRUSTED}

service_accounts:                  # the only per-identity mappings left in code
  - name: CORP\svc_airflow_sales
    platform: warehouse
    schemas: [DA_DP_SALES]
    access: writer
  - name: CORP\svc_powerbi_sales
    platform: warehouse
    schemas: [DA_DP_SALES]
    access: reader
    envs: [prod]
```

| Key | Meaning |
|---|---|
| `naming.group` | Template for group names. Fields: `{platform}`, `{schema}`, `{env}`, `{access}`, `{layer}`. Must include schema, env and access. |
| `policies.people_write_in_prod` | When `false`, no writer group is created for PROD environments. |
| `platforms.<name>.adapter` | `sqlserver`, `unity_catalog`, `postgres`, `snowflake` or a plugin. |
| `platforms.<name>.options` | Adapter options (below). `env_options` overrides them per environment. |
| `platforms.<name>.connections` | Environment → prefix of the environment variables that hold connection details. Default: `SG_<PLATFORM>_<ENV>`. |
| `schemas[].options` | Per-schema overrides, for example another `database` or `catalog`. |
| `service_accounts[]` | Technical identities mapped to a schema role. `envs` limits them to some environments. |

## Adapters

| Adapter | Reads current grants | How a group gets access | Connection variables (`<PREFIX>_…`) |
|---|---|---|---|
| `sqlserver` (beta) | yes | AD group → Windows login → DB user → member of `<schema>_reader` / `<schema>_writer` role with schema-level grants | `ODBC` (ODBC connection string) |
| `unity_catalog` (beta) | yes | Group or service principal granted `USE CATALOG` plus schema privileges | `SERVER_HOSTNAME`, `HTTP_PATH`, `TOKEN` |
| `postgres` (experimental) | not yet: full script | Group role with schema usage, privileges on all tables, default privileges | `DSN` |
| `snowflake` (experimental) | not yet: full script | Group role with usage, all and future tables/views | `ACCOUNT`, `USER`, `PASSWORD` or `AUTHENTICATOR`, `ROLE`, `WAREHOUSE` |

Adapter options:

- **sqlserver**: `database`, `domain` (prefix for group logins), `role_name` (default `{schema}_{access}`), `create_logins` (default true), `reader_privileges`, `writer_privileges`, `writer_database_privileges`.
- **unity_catalog**: `catalog`, `reader_privileges`, `writer_privileges`, `catalog_privileges`.
- **postgres**: `database`, `create_roles`, `default_privileges_for` (role that creates tables).
- **snowflake**: `database`, `create_roles`.

Want BigQuery, Oracle, Redshift, Fabric or Trino? See [docs/writing-an-adapter.md](docs/writing-an-adapter.md):
an adapter is one class, and plugins register through an entry point.

## What `apply` will and won't change

- **Adds** every grant the spec needs that is missing.
- **Revokes** a grant only when it is on a schema the spec manages **and** goes to a
  principal the spec manages (a generated group or a listed service account), for
  example a writer group in PROD after `people_write_in_prod` was turned off.
- **Reports, but keeps,** other grants on managed schemas, such as an account added by
  hand or a legacy per-use-case role. `--prune` revokes them once you have migrated.
- **Never touches** schemas that aren't in the spec.

Run `plan` first; it prints the exact SQL. Every statement is idempotent.

## In CI

```yaml
- run: pip install "schemagrants[sqlserver]"
- run: schemagrants validate access.yml
- run: schemagrants plan access.yml -p warehouse -e prod --out plan.sql
  env:
    SG_WAREHOUSE_PROD_ODBC: ${{ secrets.WAREHOUSE_PROD_ODBC }}
```

Validate on every pull request, plan on merge, apply after approval, and run `drift`
on a schedule to catch changes made outside the spec.

## Use from Python

```python
from schemagrants import load_spec, make_plan
from schemagrants.adapters import create_adapter

spec = load_spec("access.yml")
adapter = create_adapter(spec, "warehouse", "prod")
plan = make_plan(spec, "warehouse", "prod", adapter)  # full script, state unknown
print("\n".join(plan.statements(adapter)))
```

## Roadmap

- Read current grants for Postgres and Snowflake (drift and safe revokes).
- More adapters: BigQuery, Redshift, Fabric Warehouse, Oracle, Trino.
- Optional lookup of group members in Entra ID / LDAP for "who actually has access" reports.
- Read schema names from a dbt `manifest.json` and flag schemas without an access spec.
- Team packages: bundle the groups a team needs into one request.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache 2.0.
