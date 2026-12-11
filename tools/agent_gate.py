"""Validate the local task-state gate before an agent commit."""

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".agent-work" / "current-task.json"


def check(path=STATE):
    try:
        value = json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError):
        return ["No readable task state at .agent-work/current-task.json."]
    errors = []
    contract = value.get("contract")
    if not isinstance(contract, dict):
        errors.append("Missing contract object.")
    else:
        for key in ("goal", "in_scope", "out_scope", "acceptance", "definition_of_done"):
            item = contract.get(key)
            if (not isinstance(item, str) or not item.strip()) and not (isinstance(item, list) and item):
                errors.append("Contract field missing or empty: " + key)
    analyses = value.get("analyses")
    if not isinstance(analyses, list) or len(analyses) != 3:
        errors.append("Exactly three independent analyses are required.")
    elif any(not isinstance(item, dict) or not item.get("id") or not item.get("source") for item in analyses):
        errors.append("Each analysis must record id and source.")
    review = value.get("review")
    if not isinstance(review, dict) or review.get("status") != "passed":
        errors.append("Independent review status must be passed.")
    elif review.get("blocking", 1) != 0:
        errors.append("Review still has blocking findings.")
    tests = value.get("tests")
    if not isinstance(tests, list) or not tests or not all(isinstance(item, str) and item.strip() for item in tests):
        errors.append("Executed test/check evidence is required.")
    if value.get("commit_allowed") is not True:
        errors.append("commit_allowed must be true.")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if not args.check:
        parser.error("Use --check.")
    errors = check()
    if errors:
        raise SystemExit("Agent commit gate failed:\n- " + "\n- ".join(errors))
    print("Agent commit gate passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
