# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-02

### Added
- YAML access spec with naming template, policies, platforms, schemas and service accounts.
- Policy checks: owner required, group name length and characters, unique names, warnings for people
  writing in PROD and service accounts that look like groups.
- Planner with safe revokes: only managed grants are removed by default; `--prune` for the rest.
- Adapters: `sqlserver` and `unity_catalog` (read current grants), `postgres` and `snowflake` (script only).
- Plugin adapters through the `schemagrants.adapters` entry point group.
- CLI: `init`, `validate`, `groups`, `report`, `plan`, `apply`, `drift`, `adapters`.
