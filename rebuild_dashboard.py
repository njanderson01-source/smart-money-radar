#!/usr/bin/env python3
"""Embed data/analysis.json into index.html as the ANALYSIS constant.

The dashboard is a static snapshot: the browser reads the embedded object and
does not fetch live market data. Run analyze.py first if you regenerated
data/analysis.json, then run this script to update index.html.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ANALYSIS_PATH = ROOT / "data" / "analysis.json"
HTML_PATH = ROOT / "index.html"
MARKER = "const ANALYSIS = "


def main() -> None:
    if not ANALYSIS_PATH.exists():
        raise SystemExit(f"Missing {ANALYSIS_PATH.relative_to(ROOT)}. Run analyze.py first.")
    if not HTML_PATH.exists():
        raise SystemExit(f"Missing {HTML_PATH.relative_to(ROOT)}.")

    analysis = json.loads(ANALYSIS_PATH.read_text())
    html = HTML_PATH.read_text()
    start = html.find(MARKER)
    if start < 0:
        raise SystemExit("Could not find `const ANALYSIS = ` in index.html.")

    json_start = start + len(MARKER)
    decoder = json.JSONDecoder()
    try:
        _, end = decoder.raw_decode(html[json_start:])
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Could not parse the embedded ANALYSIS object: {exc}") from exc

    payload = json.dumps(analysis, separators=(",", ":"), ensure_ascii=False)
    new_html = html[:json_start] + payload + html[json_start + end :]
    HTML_PATH.write_text(new_html)
    print(f"Embedded {ANALYSIS_PATH.relative_to(ROOT)} into {HTML_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
