"""Regenerate the SAP-like VAT register, Intrastat report and document flow sample (v3.7.0).

    python tools/build_sync_sample.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vat_mapper.sync.sample import write  # noqa: E402

if __name__ == "__main__":
    for mode, (n_vat, n_int, n_flow) in write().items():
        print(f"{mode}: VAT register lines {n_vat}, Intrastat lines {n_int}, document-flow links {n_flow}")
