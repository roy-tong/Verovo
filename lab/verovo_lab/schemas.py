"""Compatibility shim: the Lab implementation lives in ``verovo_healthcheck.lab``.

The open Lab package under ``lab/`` is source-only; keeping one implementation
prevents the two copies from drifting.
"""
from __future__ import annotations

import sys
from pathlib import Path

for _parent in Path(__file__).resolve().parents:
    _candidate = _parent / "healthcheck"
    if (_candidate / "verovo_healthcheck" / "lab" / "schemas.py").is_file():
        if str(_candidate) not in sys.path:
            sys.path.insert(0, str(_candidate))
        break

from verovo_healthcheck.lab import schemas as _impl  # noqa: E402

globals().update({name: value for name, value in vars(_impl).items()
                  if not name.startswith("__")})
