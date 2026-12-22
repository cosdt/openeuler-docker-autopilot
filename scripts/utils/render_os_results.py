#!/usr/bin/env python3
"""把目录里的各 openEuler 版本结果渲染成 Markdown 列表。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.lib.upgrade_results import load_results, render_lines  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--heading", default="")
    parser.add_argument("--append-summary", action="store_true")
    args = parser.parse_args()

    lines = render_lines(load_results(args.dir))
    if args.heading:
        lines = [args.heading, "", *lines] if lines else []
    text = "\n".join(lines) + ("\n" if lines else "")
    if args.output is not None:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    if args.append_summary and text:
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as handle:
                handle.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
