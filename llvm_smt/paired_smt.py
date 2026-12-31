"""Shared checkout selection and Z3 timeout policy for paired SMT suites.

Each suite links this module locally so its content enters the replay fingerprint.
"""
import os
import sys
from pathlib import Path

import z3

FORMAL = Path(os.environ.get("FORMAL_ROOT", Path(__file__).resolve().parents[1])).resolve()


def source_root(key):
    variable = key.upper() + "_ROOT"
    if variable in os.environ:
        return Path(os.environ[variable]).resolve()

    # Standalone runs follow verify_all.py's sibling discovery.
    sys.path.insert(0, str(FORMAL / "scripts"))
    try:
        from check_source_anchors import discover_siblings
    finally:
        sys.path.pop(0)
    root = discover_siblings(FORMAL.parent).get(key)
    if root is None:
        raise FileNotFoundError(f"Set {variable} to the pinned {key} checkout")
    return root


def check_z3(solver, *, initial_timeout=5000):
    """Retry only UNKNOWN, keeping the active assertions and the resulting model."""
    result = solver.check()
    if result != z3.unknown:
        return result
    solver.set(timeout=15000)
    try:
        result = solver.check()
        if result == z3.unknown:
            raise RuntimeError(f"Z3 still returned unknown after retry: {solver.reason_unknown()}")
        return result
    finally:
        solver.set(timeout=initial_timeout)
