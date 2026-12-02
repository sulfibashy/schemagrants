# Writing an adapter

An adapter translates platform-neutral **bindings** ("this group gets reader access to
schema CRM in PROD") into the platform's own **grants** and SQL.

```python
from schemagrants.adapters.base import Adapter, DbApiConnection, env_value, require_driver
from schemagrants.core import Access, Binding, Grant


class BigQueryAdapter(Adapter):
    name = "bigquery"
    container_option = "project"  # spec option naming where schemas (datasets) live
    supports_fetch = False  # set True once fetch_grants is implemented
    status = "experimental"

    def grants_for(self, binding: Binding) -> list[Grant]:
        role = "roles/bigquery.dataViewer" if binding.access is Access.READER else "roles/bigquery.dataEditor"
        dataset = f"{self.container(binding)}.{binding.schema}"
        return [Grant(f"group:{binding.principal}", role, "SCHEMA", dataset)]

    def grant_sql(self, grant: Grant) -> list[str]:
        return [f'GRANT `{grant.privilege}` ON SCHEMA `{grant.object_name}` TO "{grant.principal}";']

    def revoke_sql(self, grant: Grant) -> list[str]:
        return [f'REVOKE `{grant.privilege}` ON SCHEMA `{grant.object_name}` FROM "{grant.principal}";']
```

## The contract

| Member | Required | What it does |
|---|---|---|
| `name` | yes | The value of `adapter:` in the spec. |
| `container_option` | usually | Option that names the database, catalog or project. Read it with `self.container(binding)`. |
| `grants_for(binding)` | yes | The grants that make one binding true. Use `object_type` values your SQL functions understand. |
| `grant_sql(grant)` / `revoke_sql(grant)` | yes | Idempotent SQL for one grant. |
| `setup_sql(binding)` | no | Idempotent statements that must run first: roles, logins, users. |
| `scoped_object_types` | no | Object types that belong to one schema. Unexpected grants on these are reported as drift. Default `{"SCHEMA", "ROLE"}`. |
| `normalize(grant)` | no | Canonical form for comparing, for example lower case on case-insensitive platforms. |
| `fetch_grants(conn, bindings)` | no | Current grants on the containers and schemas in `bindings`. Set `supports_fetch = True`. |
| `connect(prefix)` | for plan/apply | Open a connection from `<prefix>_…` environment variables. `DbApiConnection` wraps any DB-API driver. |

## Registering it

Inside this repository: add it to `BUILTIN` in `src/schemagrants/adapters/__init__.py`
and add the driver as an optional dependency in `pyproject.toml`.

As a separate package:

```toml
[project.entry-points."schemagrants.adapters"]
bigquery = "schemagrants_bigquery:BigQueryAdapter"
```

`schemagrants adapters` lists it once the package is installed.

## Testing

Use a fake connection that returns rows for the queries `fetch_grants` sends; see
`tests/conftest.py` and `tests/test_adapters.py`. Then add a planner test showing that an
in-sync platform gives an empty plan.
