"""Score how often the model picks the right function and arguments.

Needs GEMINI_API_KEY:  python src/evaluate.py
Set EVAL_PAUSE (seconds) higher if you hit the rate limit.
"""
import os
import time

import yaml

from agent import MODEL, Tools, gemini_choose
from ingest import ROOT


def is_correct(expected, call, latest):
    if expected["tool"] is None:
        return call is None
    if call is None or call[0] != expected["tool"]:
        return False
    args = {"period": latest, "scope": "All", **call[1]}
    wanted = expected.get("args", {})
    return all(str(args.get(k)) == str(v) for k, v in wanted.items())


def main():
    tools = Tools()
    cases = yaml.safe_load((ROOT / "tests" / "chat_questions.yaml").read_text(encoding="utf-8"))
    correct = 0
    for case in cases:
        time.sleep(float(os.getenv("EVAL_PAUSE", "7")))  # free tiers limit requests
        call = gemini_choose(case["q"], tools)
        ok = is_correct(case, call, tools.latest)
        correct += ok
        if not ok:
            print(f"WRONG: {case['q']}\n       got {call}")
    print(f"\n{MODEL}: {correct} of {len(cases)} correct")


if __name__ == "__main__":
    main()
