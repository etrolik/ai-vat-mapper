"""Run the Intrastat module on the bundled example data and write the Excel report.

Usage:  python tools/intrastat_demo.py [output_dir]   (default /workspace/intrastat-work)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vat_mapper.intrastat.pipeline import run_sample  # noqa: E402


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else "/workspace/intrastat-work"
    result, path = run_sample(out)
    print(f"Lines: {len(result.lines)}  findings: {len(result.findings)}  declaration lines: {len(result.declaration)}")
    print(result.root_cause_summary.to_string(index=False))
    print(result.thresholds[["reporting_country", "flow", "threshold", "cumulative_value", "obligation"]].to_string(index=False))
    print(f"Report: {path}")


if __name__ == "__main__":
    main()
