"""Run the black-box suite once on the fixed app and once per planted bug.

    python -m blackbox.run_matrix                         # every target; prints the tables
    python -m blackbox.run_matrix --target nextjs-anthropic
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

from blackbox.targets import TARGET_BUGS, TARGETS

REPO = Path(__file__).resolve().parent.parent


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


def matrix(target: str) -> tuple[list[str], bool]:
    """Markdown table for one target, and whether every result was as expected."""
    runs = {"(none: fixed)": run_suite("", target)}
    # The bugs to try are the ones the tests say they catch (@pytest.mark.catches)
    # and this target's app can switch on.
    for bug in dict.fromkeys(catches for catches, _ in runs["(none: fixed)"].values() if catches):
        if bug in TARGET_BUGS[target]:
            runs[bug] = run_suite(bug, target)

    ok = True
    lines = [
        f"## Target: `{target}`",
        "",
        "| Test (catches) | " + " | ".join(runs) + " |",
        "|---|" + "---|" * len(runs),
    ]
    for test, (catches, _) in runs["(none: fixed)"].items():
        cells = []
        if catches not in TARGET_BUGS[target]:
            catches += " (no such bug mode here)"
        for bug, res in runs.items():
            passed = res[test][1]
            if passed != (bug != catches) and bug in ("(none: fixed)", catches):
                ok = False
            cells.append(("PASS" if passed else "**FAIL**") + (" ✓" if bug == catches and not passed else ""))
        lines.append(f"| `{test}` ({catches}) | " + " | ".join(cells) + " |")
    lines += ["", "Verdict: " + ("every bug is caught by its test, and the fixed app passes." if ok else "MISMATCH.")]
    return lines, ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--target",
        action="append",
        help="target name from blackbox/targets.py; repeat for several (default: every Next.js target)",
    )
    parser.add_argument("--write", type=Path, help="also write the tables as markdown to this file")
    args = parser.parse_args()
    targets = args.target or ([os.environ["TARGET"]] if os.getenv("TARGET") else list(TARGETS))

    lines = [
        "# Black-box results",
        "",
        "Each column is one run of the whole suite against the app with one bug switched on.",
        "PASS/FAIL is the test's result. The fixed app must pass everything; each bug must fail its own test.",
        "",
    ]
    all_ok = True
    for target in targets:
        table, ok = matrix(target)
        lines += [*table, ""]
        all_ok &= ok
    text = "\n".join(lines)
    print(text)
    if args.write:
        args.write.write_text(text, encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
