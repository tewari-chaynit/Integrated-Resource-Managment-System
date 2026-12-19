"""Render a clearly labelled local test report from pytest and coverage XML."""
import argparse
from pathlib import Path
from xml.etree import ElementTree

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", required=True)
    parser.add_argument("--coverage", required=True)
    parser.add_argument("--postgres-results")
    parser.add_argument("--output", default="output/verification")
    args = parser.parse_args()
    cases = ElementTree.parse(args.results).findall(".//testcase")
    failed = sum(c.find("failure") is not None or c.find("error") is not None for c in cases)
    skipped = sum(c.find("skipped") is not None for c in cases)
    coverage = float(ElementTree.parse(args.coverage).getroot().attrib["line-rate"]) * 100
    passed = len(cases) - failed - skipped
    postgres_summary = "PostgreSQL concurrency requires a separate run."
    if args.postgres_results:
        pg_cases = ElementTree.parse(args.postgres_results).findall(".//testcase")
        pg_failed = sum(c.find("failure") is not None or c.find("error") is not None for c in pg_cases)
        pg_skipped = sum(c.find("skipped") is not None for c in pg_cases)
        postgres_summary = (f"Local PostgreSQL concurrency run: {len(pg_cases)-pg_failed-pg_skipped} passed, "
                            f"{pg_failed} failed, {pg_skipped} skipped.")
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <title>IRMS local verification</title><style>
    body{{margin:0;background:#f1f5f9;color:#0f172a;font:18px/1.5 system-ui,sans-serif}}
    main{{max-width:840px;margin:65px auto;background:white;padding:42px;border-radius:20px}}
    h1{{margin:8px 0 24px;font-size:34px}} .tag{{color:#166534;font-weight:700}}
    .cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}
    .card{{border:1px solid #cbd5e1;border-radius:12px;padding:18px}}
    strong{{display:block;font-size:32px}} footer{{color:#475569;margin-top:30px;font-size:15px}}
    </style><main><div class="tag">LOCAL FUNCTIONAL TEST RUN</div><h1>IRMS verification</h1>
    <div class="cards"><div class="card"><strong>{passed}</strong>Passed</div>
    <div class="card"><strong>{failed}</strong>Failed</div><div class="card"><strong>{skipped}</strong>Skipped</div></div>
    <p>Application line coverage <b>{coverage:.1f}%</b></p>
    <footer>Generated from local pytest and coverage XML. {postgres_summary}
    Password-reset and role-focused tests were excluded.</footer></main></html>"""
    (out / "local-functional.html").write_text(html, encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1000, "height": 650}, device_scale_factor=1)
        page.set_content(html)
        page.screenshot(path=str(out / "local-functional.png"))
        browser.close()


if __name__ == "__main__":
    main()
