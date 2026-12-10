"""Compatibility shim: the Lab analysis engine lives in ``verovo_healthcheck.lab``.

The open Lab package under ``lab/`` stays a thin source-checkout surface; the
packaged implementation is the one the conformance pack imports. Keeping one
copy prevents the two 504-line files from drifting.
"""
from __future__ import annotations

import sys
from pathlib import Path

for _parent in Path(__file__).resolve().parents:
    _candidate = _parent / "healthcheck"
    if (_candidate / "verovo_healthcheck" / "lab" / "analysis.py").is_file():
        if str(_candidate) not in sys.path:
            sys.path.insert(0, str(_candidate))
        break

from verovo_healthcheck.lab.analysis import *  # noqa: F401,F403,E402
from verovo_healthcheck.lab.analysis import _annotate_dominance  # noqa: F401,E402
