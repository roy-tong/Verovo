#!/usr/bin/env python3
"""Check relative Markdown links in README files and docs/ resolve to real files.

Catches the broken-relative-link class reported in external Issue #84 before
merge. Skips fenced code blocks and external/http/mailto links.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)")


def iter_markdown_files():
    for rel in ("README.md", "README.zh-CN.md"):
        path = ROOT / rel
        if path.is_file():
            yield path
    for path in sorted((ROOT / "docs").rglob("*.md")):
        yield path


def find_broken_links(path: Path) -> list:
    text = path.read_text(encoding="utf-8", errors="ignore")
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", "", text)
    broken = []
    for match in LINK_RE.finditer(text):
        url = match.group(1).strip().strip("<>")
        if not url or url.startswith(("http://", "https://", "mailto:", "tel:", "#")):
            continue
        rel = url.split("#", 1)[0]
        if not rel:
            continue
        target = (path.parent / rel).resolve()
        try:
            target.relative_to(ROOT.resolve())
        except ValueError:
            # Links escaping repo root (e.g. sibling docs) are still checked on disk.
            pass
        if not target.exists():
            broken.append("%s -> %s" % (path.relative_to(ROOT), rel))
    return broken


def main() -> int:
    broken = []
    files = list(iter_markdown_files())
    for path in files:
        broken.extend(find_broken_links(path))
    if broken:
        for item in broken:
            print("BROKEN_LINK: %s" % item, file=sys.stderr)
        return 1
    print("Markdown relative links OK across %d files" % len(files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
