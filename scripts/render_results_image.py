"""Render docs/bug-zoo-results.md as an image for the README and portfolio.

    python scripts/bug_zoo.py --write          # first: regenerate the results
    python scripts/render_results_image.py     # then: writes docs/bug-zoo-results.png

Uses a locally installed Chrome or Edge in headless mode.
"""

from __future__ import annotations

import html
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "bug-zoo-results.md"
OUT = ROOT / "docs" / "bug-zoo-results.png"

BROWSERS = [
    "chrome",
    "google-chrome",
    "chromium",
    "msedge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def table_after(md: str, heading: str) -> list[list[str]]:
    lines = md[md.index(heading) :].splitlines()[2:]
    rows = []
    for line in lines:
        if not line.startswith("|"):
            break
        rows.append([c.strip() for c in line.strip("|").split("|")])
    return [rows[0], *rows[2:]]  # drop the |---| separator


def strip_md(text: str) -> str:
    return text.replace("`", "").replace("*", "")


def build_html(md: str) -> str:
    matrix = table_after(md, "## Matrix")
    totals = {strip_md(r[0]): (r[1], r[2]) for r in table_after(md, "## Totals")[1:]}
    modes = [strip_md(c) for c in matrix[0][1:]]

    head = "".join(
        f'<th class="{"fixed" if m == "fixed" else ""}">{html.escape(m.replace("_", " "))}</th>' for m in modes
    )
    body = []
    for row in matrix[1:]:
        test, bug = strip_md(row[0]).rsplit(" (", 1)
        cells = []
        for mode, raw in zip(modes, row[1:], strict=False):
            value = strip_md(raw)
            label = {"CAUGHT": "CAUGHT", "fail": "fail", "pass": "pass"}[value]
            cls = f"{label.lower()} {'fixed' if mode == 'fixed' else ''}"
            cells.append(f'<td class="{cls}"><span>{label}</span></td>')
        body.append(
            f'<tr><th class="test"><div class="bug">{html.escape(bug.rstrip(")").replace("_", " "))}</div>'
            f'<div class="name">{html.escape(test)}</div></th>{"".join(cells)}</tr>'
        )
    foot = "".join(
        f'<td class="total {"fixed" if m == "fixed" else ""}">'
        f'<b>{totals[m][0]}</b> passed<br><span class="{"bad" if totals[m][1] != "0" else "good"}">'
        f"{totals[m][1]} failed</span></td>"
        for m in modes
    )
    total_tests = int(totals["fixed"][0]) + int(totals["fixed"][1])

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
  body {{ margin: 0; background: #f6f5f2; font: 15px/1.4 "Segoe UI", system-ui, -apple-system, sans-serif; color: #1f2328; }}
  .card {{ margin: 28px; padding: 28px 32px 24px; background: #fff; border-radius: 14px; box-shadow: 0 1px 3px rgba(0,0,0,.08); display: inline-block; }}
  h1 {{ font-size: 24px; margin: 0 0 6px; letter-spacing: -.01em; }}
  p.sub {{ margin: 0 0 22px; color: #57606a; font-size: 15px; }}
  table {{ border-collapse: separate; border-spacing: 0; }}
  thead th {{ font-size: 12.5px; font-weight: 600; color: #57606a; text-transform: uppercase; letter-spacing: .04em;
             padding: 0 6px 10px; width: 112px; vertical-align: bottom; text-align: center; }}
  thead th.corner {{ text-align: left; width: auto; padding-left: 0; }}
  th.test {{ text-align: left; padding: 10px 24px 10px 0; font-weight: normal; border-top: 1px solid #eaeef2; }}
  .bug {{ font-weight: 600; font-size: 15px; }}
  .name {{ font: 12.5px ui-monospace, "Cascadia Mono", Consolas, monospace; color: #6e7781; }}
  td {{ text-align: center; padding: 8px 6px; border-top: 1px solid #eaeef2; }}
  td span {{ display: inline-block; min-width: 72px; padding: 5px 0; border-radius: 6px; font-size: 13px; font-weight: 600; }}
  td.pass span {{ color: #1a7f37; background: #eef8f0; font-weight: 500; }}
  td.fail span {{ color: #9a3412; background: #fff1e6; }}
  td.caught span {{ color: #fff; background: #cf222e; letter-spacing: .03em; }}
  .fixed {{ background: #f0f7f1; }}
  thead th.fixed {{ color: #1a7f37; border-radius: 8px 8px 0 0; padding-top: 8px; }}
  tfoot td {{ font-size: 13px; color: #57606a; padding-top: 12px; padding-bottom: 12px; border-top: 2px solid #d0d7de; }}
  tfoot td.fixed {{ border-radius: 0 0 8px 8px; }}
  tfoot th {{ text-align: left; font-size: 13px; color: #57606a; font-weight: 600; border-top: 2px solid #d0d7de; }}
  .good {{ color: #1a7f37; }} .bad {{ color: #cf222e; font-weight: 600; }}
  .legend {{ margin-top: 16px; font-size: 13px; color: #57606a; }}
  .legend span {{ display: inline-block; padding: 2px 8px; border-radius: 5px; font-weight: 600; margin: 0 4px 0 14px; }}
</style></head><body><div class="card">
  <h1>AI Chatbot Context &amp; Memory: Common Bugs and How to Test for Them</h1>
  <p class="sub">The full suite of {total_tests} tests, run once with no bugs and once with each bug switched on.
     The fixed version passes everything; every bug is caught by the test written for it.</p>
  <table>
    <thead><tr><th class="corner">Test (the bug it targets)</th>{head}</tr></thead>
    <tbody>{"".join(body)}</tbody>
    <tfoot><tr><th>Whole suite</th>{foot}</tr></tfoot>
  </table>
  <div class="legend">
    <span style="color:#fff;background:#cf222e">CAUGHT</span>the test written for this bug failed
    <span style="color:#9a3412;background:#fff1e6">fail</span>another test noticed it too
    <span style="color:#1a7f37;background:#eef8f0">pass</span>test passed
  </div>
</div></body></html>"""


def find_browser() -> str:
    for name in BROWSERS:
        path = shutil.which(name) or (name if Path(name).exists() else None)
        if path:
            return path
    sys.exit("No Chrome or Edge found; install one or add it to PATH.")


def main() -> int:
    page = build_html(RESULTS.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "results.html"
        src.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                find_browser(),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                "--window-size=1840,860",
                f"--screenshot={OUT}",
                src.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
