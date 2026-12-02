"""Copy README, CONTRIBUTING and CHANGELOG into docs/ so the site and GitHub show the same text.

Run before `mkdocs build` or `mkdocs serve`. The copies are git-ignored.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REPO = "https://github.com/sulfibashy/schemagrants/blob/main/"

LINKS = {
    "](docs/writing-an-adapter.md)": "](writing-an-adapter.md)",
    "](CONTRIBUTING.md)": "](contributing.md)",
    "](CHANGELOG.md)": "](changelog.md)",
    "](SECURITY.md)": f"]({REPO}SECURITY.md)",
}


def copy(source: str, target: str) -> None:
    text = (ROOT / source).read_text(encoding="utf-8")
    for old, new in LINKS.items():
        text = text.replace(old, new)
    (DOCS / target).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    copy("README.md", "index.md")
    copy("CONTRIBUTING.md", "contributing.md")
    copy("CHANGELOG.md", "changelog.md")
    print("docs prepared")
