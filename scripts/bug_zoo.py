"""Run the whole test suite once per bug mode and summarize what each run caught.

    python scripts/bug_zoo.py              # prints the matrix
    python scripts/bug_zoo.py --write      # also writes docs/ and the README tables

Needs the test database running (docker compose up -d).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Bug  # noqa: E402

MODES = ["fixed"] + [b.value for b in Bug]


@dataclass
class TestResult:
    name: str
    passed: bool
    catches: str | None
    message: str = ""


@dataclass
class Run:
    mode: str
    output: str = ""
    results: dict[str, TestResult] = field(default_factory=dict)

    @property
    def failed(self) -> list[TestResult]:
        return [r for r in self.results.values() if not r.passed]


def run_mode(mode: str) -> Run:
    env = dict(os.environ)
    env["BUG_MODES"] = "" if mode == "fixed" else mode
    env["PYTHONIOENCODING"] = "utf-8"
    env["COLUMNS"] = "100"
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = Path(tmp) / "junit.xml"
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-vv",
                "--tb=no",
                "-rf",
                "--color=no",
                "-o",
                "console_output_style=classic",
                "-p",
                "no:cacheprovider",
                "-o",
                "junit_family=xunit1",
                f"--junitxml={xml_path}",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        tree = ET.parse(xml_path)

    run = Run(mode, output=proc.stdout)
    for case in tree.iter("testcase"):
        name = f"{case.get('classname', '').split('.')[-1]}::{case.get('name')}"
        catches = None
        for prop in case.iter("property"):
            if prop.get("name") == "catches":
                catches = prop.get("value")
        failure = case.find("failure")
        if failure is None:
            failure = case.find("error")
        message = ""
        if failure is not None:
            message = (failure.get("message") or "").split("\n")[0]
        run.results[name] = TestResult(name, failure is None, catches, message)
    return run


def render(runs: list[Run]) -> str:
    fixed = runs[0]
    zoo_tests = [r for r in fixed.results.values() if r.catches]
    other_tests = [r for r in fixed.results.values() if not r.catches]

    lines = ["## Matrix: bug-zoo tests × bug modes", ""]
    lines.append("| Test (catches) | " + " | ".join(f"`{r.mode}`" for r in runs) + " |")
    lines.append("|---|" + "---|" * len(runs))
    for t in zoo_tests:
        cells = []
        for run in runs:
            res = run.results[t.name]
            if res.passed:
                cells.append("pass")
            else:
                cells.append("**CAUGHT**" if run.mode == t.catches else "fail")
        lines.append(f"| `{t.name.split('::')[1]}` ({t.catches}) | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append(
        "**CAUGHT** = the test written for this bug failed. *fail* = a different test "
        "also noticed the bug (bugs have overlapping symptoms)."
    )

    lines += ["", "## Totals per mode (whole suite)", ""]
    lines.append("| Mode | Passed | Failed | Caught by its dedicated test |")
    lines.append("|---|---|---|---|")
    for run in runs:
        total = len(run.results)
        failed = len(run.failed)
        if run.mode == "fixed":
            verdict = "n/a (all must pass)" if failed == 0 else "**REGRESSION**"
        else:
            dedicated = [r for r in run.results.values() if r.catches == run.mode]
            verdict = "yes" if dedicated and all(not r.passed for r in dedicated) else "**NO**"
        lines.append(f"| `{run.mode}` | {total - failed} | {failed} | {verdict} |")

    lines += ["", "## Failure messages from each bug's dedicated test", ""]
    for run in runs[1:]:
        for r in run.results.values():
            if r.catches == run.mode and not r.passed:
                lines.append(f"**`{run.mode}`** — `{r.name}`")
                lines.append("")
                lines.append(f"> {r.message}")
                lines.append("")
        others = [r for r in run.failed if r.catches != run.mode]
        if others:
            lines.append("Also failed: " + ", ".join(f"`{r.name.split('::')[1]}`" for r in others))
            lines.append("")

    lines += ["", f"General tests (no bug target): {len(other_tests)}, all run in every mode.", ""]
    return "\n".join(lines)


def render_readme_tables(runs: list[Run]) -> str:
    """The compact version of the matrix and totals that goes in README.md."""
    zoo_tests = [r for r in runs[0].results.values() if r.catches]
    lines = ["| Test (bug it targets) | " + " | ".join(r.mode for r in runs) + " |", "|---|" + "---|" * len(runs)]
    for t in zoo_tests:
        cells = []
        for run in runs:
            res = run.results[t.name]
            cells.append("pass" if res.passed else ("**CAUGHT**" if run.mode == t.catches else "fail"))
        lines.append(f"| `{t.name.split('::')[1]}` | " + " | ".join(cells) + " |")
    lines += ["", "| Mode | Passed | Failed |", "|---|---|---|"]
    for run in runs:
        lines.append(f"| {run.mode} | {len(run.results) - len(run.failed)} | {len(run.failed)} |")
    return "\n".join(lines)


def update_readme(runs: list[Run]) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    start, end = "<!-- results:start -->", "<!-- results:end -->"
    if start in text and end in text:
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        readme.write_text(f"{before}{start}\n{render_readme_tables(runs)}\n{end}{after}", encoding="utf-8")
        print("updated README.md results tables")


MACHINE_SPECIFIC = ("platform ", "rootdir:", "cachedir:", "plugins:", "configfile:", "asyncio:")


def clean_output(output: str, max_failed_line: int = 320) -> str:
    """Make pytest output readable as a document.

    Drops machine-specific header lines and pytest's assertion-introspection
    dumps under each FAILED line, keeping the FAILED line itself (with the
    test's own failure message) capped at a readable length.
    """
    kept, in_summary = [], False
    for line in output.splitlines():
        if line.startswith(MACHINE_SPECIFIC) or "generated xml file" in line:
            continue
        if "short test summary info" in line:
            in_summary = True
        elif in_summary and not line.startswith(("FAILED", "=")):
            continue
        if line.startswith("FAILED") and len(line) > max_failed_line:
            line = line[:max_failed_line] + " ..."
        kept.append(line)
    return "\n".join(kept)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="write docs/bug-zoo-results.md")
    args = parser.parse_args()

    runs = []
    for mode in MODES:
        print(f"running mode: {mode} ...", flush=True)
        runs.append(run_mode(mode))

    report = render(runs)
    print()
    print(report)

    if args.write:
        out = ROOT / "docs" / "bug-zoo-results.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text(
            "# Bug zoo results\n\nGenerated by `python scripts/bug_zoo.py --write`.\n\n" + report,
            encoding="utf-8",
        )
        print(f"wrote {out.relative_to(ROOT)}")

        raw_dir = ROOT / "docs" / "pytest-output"
        raw_dir.mkdir(exist_ok=True)
        for run in runs:
            (raw_dir / f"{run.mode}.txt").write_text(
                f"$ BUG_MODES={'' if run.mode == 'fixed' else run.mode} pytest -vv --tb=no -rf\n\n"
                f"{clean_output(run.output)}\n",
                encoding="utf-8",
            )
        print(f"wrote {raw_dir.relative_to(ROOT)}/<mode>.txt")
        update_readme(runs)

    fixed_ok = not runs[0].failed
    all_caught = all(any(r.catches == run.mode and not r.passed for r in run.results.values()) for run in runs[1:])
    return 0 if fixed_ok and all_caught else 1


if __name__ == "__main__":
    sys.exit(main())
