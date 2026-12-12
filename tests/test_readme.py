import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
README_PATH = REPO_ROOT / "README.md"
VALIDATION_PATH = REPO_ROOT / "data" / "gold" / "validation.json"

REQUIRED_HEADINGS = (
    "Live app",
    "The problem",
    "The solution",
    "Architecture",
    "Validation results",
    "Run it locally",
    "Tech and why",
    "Limitations",
    "Security",
    "Data attribution",
)


def _readme_text():
    return README_PATH.read_text(encoding="utf-8")


def _heading_names(text):
    pattern = r"^##\s+(.+?)\s*$"
    return [match.group(1).strip() for match in re.finditer(pattern, text, re.MULTILINE)]


def _section(text, heading):
    match = re.search(rf"^##\s+{re.escape(heading)}\s*$", text, re.MULTILINE)
    assert match is not None, f"missing heading: {heading}"
    start = match.end()
    next_heading = re.search(r"^##\s+", text[start:], re.MULTILINE)
    end = start + next_heading.start() if next_heading else len(text)
    return text[start:end]


def test_readme_exists():
    assert README_PATH.is_file()


def test_readme_sections_are_present_in_order():
    headings = _heading_names(_readme_text())
    positions = []
    for heading in REQUIRED_HEADINGS:
        assert heading in headings, f"missing section: {heading}"
        positions.append(headings.index(heading))
    assert positions == sorted(positions)


def test_readme_opens_with_title_and_one_line_pitch():
    lines = [line.strip() for line in _readme_text().splitlines() if line.strip()]
    assert lines[0] == "# WhyEngine"
    assert lines[1].startswith("**Live app:**")
    assert "https://" in lines[1]
    pitch = lines[2]
    assert not pitch.startswith("#")
    assert len(pitch) <= 240


def test_readme_has_live_app_link_or_placeholder():
    text = _readme_text()
    assert "LIVE_APP_URL" in text or re.search(r"https://[^\s]+\.streamlit\.app", text)


def test_readme_has_mermaid_architecture_diagram():
    assert "```mermaid" in _readme_text()


def test_readme_validation_numbers_match_validation_json():
    data = json.loads(VALIDATION_PATH.read_text(encoding="utf-8"))
    metrics = data["metrics"]
    section = _section(_readme_text(), "Validation results")
    expected = (
        f"{metrics['attribution_top3']['mean']:.3f}",
        f"{metrics['attribution_exact']['mean']:.3f}",
        f"{metrics['naive_attribution_top3']['mean']:.3f}",
        f"{metrics['detection_recall']['mean']:.3f}",
        f"{metrics['false_alarm_rate']['mean']:.2%}",
    )
    for value in expected:
        assert value in section, f"validation number missing from README: {value}"
    assert "MISSED" in section
    assert str(data["parameters"]["seed_count"]) in section


def test_readme_states_honest_limits():
    text = _readme_text().lower()
    for phrase in ("synthetic", "batch", "total revenue", "sleep"):
        assert phrase in text


def test_security_and_architecture_docs_exist():
    assert (REPO_ROOT / "SECURITY.md").is_file()
    assert (REPO_ROOT / "docs" / "architecture.md").is_file()


@pytest.mark.data
def test_committed_data_files_match_manifests():
    from scripts.make_manifest import verify_manifest

    verify_manifest(REPO_ROOT / "data" / "gold")
    verify_manifest(REPO_ROOT / "exports")
