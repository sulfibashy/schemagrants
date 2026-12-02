# Contributing

Thanks for helping. The project aims to stay small: one spec, one planner, and a thin
adapter per platform.

## Set up

```bash
git clone https://github.com/sulfibashy/schemagrants
cd schemagrants
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## Ground rules

- Every statement an adapter emits must be safe to run twice.
- Revokes must stay limited to grants the spec manages (see `planner.py`).
- New behaviour needs tests; adapters are tested with a fake connection, so no database is needed.
- Keep platform specifics inside the adapter. The spec and planner stay platform-neutral.

## Adding a platform

Read [docs/writing-an-adapter.md](docs/writing-an-adapter.md). You can ship it in this repo
(add it to `BUILTIN` in `adapters/__init__.py`) or as a separate package with an entry point.

## Releasing (maintainers)

1. Update `__version__` in `src/schemagrants/__init__.py` and add a `CHANGELOG.md` section for that version.
2. Merge to `main`.
3. Run **Actions → release → Run workflow** (or push a tag `vX.Y.Z`). It tests, builds, publishes to PyPI
   (trusted publishing), creates the GitHub release and tag from the changelog, and updates the docs site.

## Docs site

```bash
pip install -r docs/requirements.txt
python docs/prepare.py && mkdocs serve
```
