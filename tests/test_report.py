import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import report  # noqa: E402


@pytest.fixture(autouse=True)
def temp_folders(tmp_path, monkeypatch):
    """Tests must not touch your real decks or action list."""
    monkeypatch.setattr(report, "OUT", tmp_path)
    monkeypatch.setattr(report, "ACTIONS", tmp_path / "actions.csv")


def cover_text(path):
    return " ".join(s.text_frame.text for s in Presentation(path).slides[0].shapes
                    if s.has_text_frame)


def test_draft_then_approval():
    draft = report.build("2026-11")
    assert report.DRAFT_MARK in cover_text(draft)
    final = report.approve("2026-11", "A Reviewer")
    assert "Approved by A Reviewer" in cover_text(final)


def test_rebuilding_keeps_edited_actions():
    report.build("2026-11")
    text = report.ACTIONS.read_text().replace("TBD", "Asha")
    report.ACTIONS.write_text(text)
    report.build("2026-11")
    assert "Asha" in report.ACTIONS.read_text()
    assert report.ACTIONS.read_text() == text
