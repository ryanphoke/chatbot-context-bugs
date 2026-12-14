"""Run the black-box suite once on the fixed app and once per planted bug.

    python -m blackbox.run_matrix                  # prints the table
    python -m blackbox.run_matrix --write docs/blackbox_results.md

Pass criteria: the fixed app passes every test, and every bug makes the
test that targets it fail. Exit code 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUGS = ["trim_newest", "split_tool_pair", "shared_memory", "stale_facts_cache"]


def run_suite(bug: str, target: str) -> dict[str, tuple[str, bool]]:
    """Returns {test name: (bug it catches, passed)}."""
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "r.xml"
        env = os.environ | {"BUG_MODES": bug, "TARGET": target}
        subprocess.run(
            [sys.executable, "-m", "pytest", "blackbox", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}"],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
        )
        if not xml.exists():
            raise RuntimeError(f"pytest produced no report for BUG_MODES={bug!r}")
        results = {}
        for case in ET.parse(xml).iter("testcase"):
            props = {p.get("name"): p.get("value") for p in case.iter("property")}
            failed = case.find("failure") is not None or case.find("error") is not None
            results[case.get("name", "")] = (props.get("catches") or "", not failed)
        return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", default=os.getenv("TARGET", "nextjs"))
    parser.add_argument("--write", type=Path, help="also write the table as markdown to this file")
    args = parser.parse_args()

    runs = {"(none: fixed)": run_suite("", args.target)}
    for bug in BUGS:
        runs[bug] = run_suite(bug, args.target)

    tests = list(runs["(none: fixed)"])
    ok = True
    lines = [
        f"# Black-box results: `{args.target}` target",
        "",
        "Each column is one run of the whole suite against the app with one bug switched on.",
        "PASS/FAIL is the test's result. The fixed app must pass everything; each bug must fail its own test.",
        "",
        "| Test (catches) | " + " | ".join(runs) + " |",
        "|---|" + "---|" * len(runs),
    ]
    for test in tests:
        catches = runs["(none: fixed)"][test][0]
        cells = []
        for bug, res in runs.items():
            passed = res[test][1]
            expected_pass = bug != catches
            if passed != expected_pass and (bug == "(none: fixed)" or bug == catches):
                ok = False
            mark = "PASS" if passed else "**FAIL**"
            cells.append(mark + (" ✓" if bug == catches and not passed else ""))
        lines.append(f"| `{test}` ({catches}) | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Verdict: " + ("every bug is caught by its test, and the fixed app passes." if ok else "MISMATCH, see table."),
    ]
    table = "\n".join(lines) + "\n"
    print(table)
    if args.write:
        args.write.write_text(table, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
