# Publishing schemagrants

The repository lives at https://github.com/sulfibashy/schemagrants.

## One-time setup

1. **PyPI trusted publishing** (no token stored in GitHub). On https://pypi.org go to
   **Your account → Publishing → Add a pending publisher** and enter:
   - PyPI project name: `schemagrants`
   - Owner: `sulfibashy`, repository: `schemagrants`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
2. **Docs site**: in the repository, **Settings → Pages → Source: GitHub Actions**.
3. **Community**: **Settings → General → Features → Discussions** on.

## Releasing

1. Set `__version__` in `src/schemagrants/__init__.py` and add a matching `## [X.Y.Z]` section to `CHANGELOG.md`.
2. Push to `main`.
3. Run **Actions → release → Run workflow** (or push the tag `vX.Y.Z`).

The workflow tests and builds the package, publishes it to PyPI, creates the GitHub release and tag
`vX.Y.Z` with the changelog notes, and deploys the docs to https://sulfibashy.github.io/schemagrants/.

A pending publisher does not reserve the name on PyPI, so run the first release soon after adding it.
