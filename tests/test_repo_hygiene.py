import importlib
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
APPROVED_RUNTIME = {"streamlit", "pandas", "pyarrow"}
TOP_LEVEL_PACKAGES = ["pipeline", "engine", "validation", "narrate", "app", "exports"]
PROGRESS_HEADINGS = [
    "## Project snapshot (static)",
    "## Environment (facts, not assumptions)",
    "## Stage status",
    "## Contracts (authoritative; change only through a Decision)",
    "## Decisions log (append only)",
    "## Numbers (measured vs budget)",
    "## Open issues for the human",
    "## Stage entries",
]
PLACEHOLDER_VALUES = {"", "changeme", "placeholder", "your-key-here", "null", "none"}


def _requirement_lines(name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


def _is_placeholder(value):
    if value.lower() in PLACEHOLDER_VALUES:
        return True
    return value.startswith("<") and value.endswith(">")


def test_gitignore_contains_env():
    text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    entries = {line.strip() for line in text.splitlines()}
    assert ".env" in entries


def test_requirements_are_exactly_pinned():
    for name in ("requirements.txt", "requirements-dev.txt", "requirements-spark.txt"):
        for line in _requirement_lines(name):
            if line.startswith("-r "):
                assert line == "-r requirements.txt", f"unexpected include: {line}"
                continue
            assert re.fullmatch(r"[A-Za-z0-9_.\-]+==[^\s=]+", line), f"unpinned: {line}"


def test_runtime_requirements_are_approved():
    names = set()
    for line in _requirement_lines("requirements.txt"):
        names.add(line.split("==", 1)[0].strip().lower())
    assert names == APPROVED_RUNTIME


def test_env_example_has_only_placeholders():
    for line in _requirement_lines(".env.example"):
        key, separator, value = line.partition("=")
        assert key and separator, f"malformed line: {line}"
        assert _is_placeholder(value.strip()), f"real-looking secret for {key}"


def test_agents_and_progress_files_exist():
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    progress = (REPO_ROOT / "progress.md").read_text(encoding="utf-8")
    assert agents.strip()
    for heading in PROGRESS_HEADINGS:
        assert heading in progress, f"missing heading: {heading}"


def test_top_level_packages_import():
    for package in TOP_LEVEL_PACKAGES:
        module = importlib.import_module(package)
        assert module is not None


def test_gitattributes_forces_lf_for_data_json():
    text = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    rules = [
        line.split()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert any(
        parts and parts[0] == "data/gold/*.json" and "eol=lf" in parts[1:] for parts in rules
    )
