#!/usr/bin/env python3
"""Keep README `verovo==X.Y.Z` install pins equal to package `__version__` and ban hardcoded star counts.

Default is `--check` (read-only, CI friendly); `--write` updates pinned versions
from `healthcheck/verovo_healthcheck/__init__.py`.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README_FILES = ("README.md", "README.zh-CN.md")
PIN_RE = re.compile(r"(verovo==)(\d+\.\d+\.\d+(?:rc\d+)?)")
HARDCODED_STAR_RES = (
    re.compile(r"\b\d{2,5}\s*★"),
    re.compile(r"\b\d{2,5}\s+stars\b", re.IGNORECASE),
)


def current_version() -> str:
    init_text = (ROOT / "healthcheck" / "verovo_healthcheck" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', init_text)
    if not match:
        raise RuntimeError("cannot find __version__ in healthcheck/verovo_healthcheck/__init__.py")
    return match.group(1)


def check_text(text: str, version: str, label: str):
    errors = []
    pins = sorted({m.group(2) for m in PIN_RE.finditer(text)})
    for pin in pins:
        if pin != version:
            errors.append("%s: install pin verovo==%s != package version %s" % (label, pin, version))
    for pattern in HARDCODED_STAR_RES:
        for match in pattern.finditer(text):
            errors.append("%s: hardcoded star count %r (use dynamic shields badge or omit count)" % (label, match.group(0)))
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="rewrite mismatched verovo== pins in README files")
    parser.add_argument("--check", action="store_true", help="check only (default)")
    options = parser.parse_args(argv)

    version = current_version()
    errors = []
    for rel in README_FILES:
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        if options.write:
            updated = PIN_RE.sub(lambda m: m.group(1) + version, text)
            if updated != text:
                path.write_text(updated, encoding="utf-8")
                print("updated %s install pin to %s" % (rel, version))
            text = updated
        errors.extend(check_text(text, version, rel))

    if errors:
        for item in errors:
            print("README_SYNC_FAIL: %s" % item, file=sys.stderr)
        return 1
    print("README install pins match verovo %s; no hardcoded star counts" % version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
