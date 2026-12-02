"""Starter spec written by ``schemagrants init``."""

STARTER_SPEC = """\
# schemagrants access spec
# Every schema gets a reader group and a writer group per environment.
# People join groups through your identity tool (IDAM, Entra ID, Okta).
# Only service accounts are mapped here, in code.
version: 1

naming:
  group: "{platform}-{schema}-{env}-{access}"   # -> WAREHOUSE-CRM-PR-READER
  case: upper
  envs: {prod: PR, nonprod: NP}
  access: {reader: READER, writer: WRITER}
  max_length: 64

policies:
  people_write_in_prod: false   # no writer group in PROD: writes only through service accounts
  require_owner: true
  prod_envs: [prod]

platforms:
  warehouse:
    adapter: sqlserver
    options:
      database: STANDARDISED
      domain: CORP              # groups become CORP\\<GROUP> logins
    connections:                # env -> prefix of variables, e.g. SG_WAREHOUSE_PROD_ODBC
      prod: SG_WAREHOUSE_PROD
      nonprod: SG_WAREHOUSE_NP
  lakehouse:
    adapter: unity_catalog
    options:
      catalog: bronze
    env_options:
      nonprod: {catalog: bronze_dev}
    connections:                # SG_LAKEHOUSE_PROD_SERVER_HOSTNAME, _HTTP_PATH, _TOKEN
      prod: SG_LAKEHOUSE_PROD
      nonprod: SG_LAKEHOUSE_NP

schemas:
  - name: CRM
    layer: bronze
    owner: crm-source-team
    platforms: [warehouse, lakehouse]
  - name: DA_DP_SALES
    layer: gold
    owner: sales-data-product-team
    platforms: [warehouse]

service_accounts:
  - name: CORP\\svc_airflow_crm
    platform: warehouse
    schemas: [CRM]
    access: writer
  - name: CORP\\svc_powerbi_sales
    platform: warehouse
    schemas: [DA_DP_SALES]
    access: reader
    envs: [prod]
"""
