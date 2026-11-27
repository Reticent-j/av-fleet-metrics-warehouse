"""Check that a freshly generated summary.json reproduces the committed one.

Strings, booleans, keys and integer counts must match exactly. Floats must agree to
within ``--atol`` (absolute) or ``--rtol`` (relative): enough to absorb last-bit
differences between BLAS builds and operating systems, far too tight to hide a
changed result.

    python scripts/compare_summary.py expected.json actual.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


def compare(a: object, b: object, path: str, rtol: float, atol: float) -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return [f"{path}: keys differ ({sorted(a)} vs {sorted(b)})"]
        return [e for k in a for e in compare(a[k], b[k], f"{path}.{k}", rtol, atol)]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} vs {len(b)}"]
        return [
            e
            for i, (x, y) in enumerate(zip(a, b, strict=True))
            for e in compare(x, y, f"{path}[{i}]", rtol, atol)
        ]
    if isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or a is None:
        return [] if a == b else [f"{path}: {a!r} != {b!r}"]
    if isinstance(a, int) and isinstance(b, int):
        return [] if a == b else [f"{path}: {a} != {b}"]
    if isinstance(a, int | float) and isinstance(b, int | float):
        ok = math.isclose(a, b, rel_tol=rtol, abs_tol=atol)
        return [] if ok else [f"{path}: {a} != {b}"]
    return [f"{path}: type mismatch {type(a).__name__} vs {type(b).__name__}"]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("expected", type=Path)
    p.add_argument("actual", type=Path)
    p.add_argument("--rtol", type=float, default=1e-6)
    p.add_argument("--atol", type=float, default=5e-3)
    args = p.parse_args()
    errors = compare(
        json.loads(args.expected.read_text()),
        json.loads(args.actual.read_text()),
        "summary",
        args.rtol,
        args.atol,
    )
    for e in errors:
        print(e)
    print("summary reproduces" if not errors else f"{len(errors)} difference(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
