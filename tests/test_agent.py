import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from agent import HELP, TOOL_NAMES, Tools, ask  # noqa: E402

TOOLS = Tools()


def run(call):
    return ask("q", TOOLS, choose=lambda question, tools: call)[0]


def test_every_expected_call_in_the_question_set_runs():
    cases = yaml.safe_load((ROOT / "tests" / "chat_questions.yaml").read_text(encoding="utf-8"))
    for case in cases:
        if case["tool"]:
            assert case["tool"] in TOOL_NAMES
            args = dict(case["args"])
            if case["tool"] in ("get_kpi", "compare_periods"):
                args.setdefault("scope", "All")
            assert not run((case["tool"], args)).startswith("I couldn't"), case["q"]


def test_bad_calls_are_handled():
    assert run(None) == HELP
    assert run(("delete_data", {})) == HELP
    assert run(("get_kpi", {"scope": "Mars", "metric": "sla_pct"})).startswith("I couldn't")
    assert run(("rank_sites", {"metric": "happiness"})).startswith("I couldn't")


def test_missing_file_is_reported():
    assert "West-C" in run(("missing_submissions", {"period": "2026-09"}))
