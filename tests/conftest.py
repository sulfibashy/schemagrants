from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from schemagrants.spec import Spec, load_spec, parse_spec

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "access.yml"


@pytest.fixture
def example_path() -> Path:
    return EXAMPLE


@pytest.fixture
def example_spec() -> Spec:
    return load_spec(EXAMPLE)


@pytest.fixture
def example_data() -> dict[str, Any]:
    return copy.deepcopy(yaml.safe_load(EXAMPLE.read_text(encoding="utf-8")))


@pytest.fixture
def make_spec():
    def _make(data: dict[str, Any]) -> Spec:
        return parse_spec(data)

    return _make


class FakeConnection:
    """Answers queries from a list of (substring, rows) pairs and records executed SQL."""

    def __init__(self, answers: list[tuple[str, list[tuple[Any, ...]]]] | None = None) -> None:
        self.answers = answers or []
        self.executed: list[str] = []
        self.queries: list[str] = []
        self.closed = False

    def execute(self, sql: str) -> None:
        self.executed.append(sql)

    def query(self, sql: str) -> list[tuple[Any, ...]]:
        self.queries.append(sql)
        for needle, rows in self.answers:
            if needle in sql:
                return rows
        return []

    def close(self) -> None:
        self.closed = True
