# Security

`schemagrants` changes who can read and write data, so please report security problems
privately: open a [GitHub security advisory](https://github.com/sulfibashy/schemagrants/security/advisories/new)
instead of a public issue.

Good practice when you use it:

- Keep connection details in environment variables or your CI secret store, never in the spec.
- Run `plan` and review the SQL before `apply` in production.
- Run `apply` with an identity that can manage grants on the managed schemas only.
