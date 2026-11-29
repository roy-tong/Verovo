"""Runtime auto-discovery: find local agent logs without user configuration.

Supported runtimes:
- Codex (rollout JSONL): ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl  [supported]
- Claude Code: ~/.claude/projects/<munged-path>/*.jsonl                 [supported]

Discovery reports what it found even when no adapter matches, so the user
always knows which of their runtimes the current release can read.
"""
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional
from datetime import datetime, timedelta, timezone

ROLLOUT_NAME = re.compile(
    r"^rollout-(\d{4})-(\d{2})-(\d{2})T\d{2}-\d{2}-\d{2}-[0-9a-fA-F-]+(?:_[0-9a-fA-F-]+)?\.jsonl$"
)


@dataclass
class RuntimeFound:
    runtime: str                 # "codex" | "claude"
    supported: bool
    root: str
    files: List[str] = field(default_factory=list)
    note: str = ""


@dataclass
class DiscoveryResult:
    runtimes: List[RuntimeFound] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def selected_files(self) -> List[str]:
        for rt in self.runtimes:
            if rt.supported and rt.files:
                return rt.files
        return []

    def primary(self) -> Optional[RuntimeFound]:
        for rt in self.runtimes:
            if rt.supported and rt.files:
                return rt
        return None


def _home(home: Optional[str] = None) -> str:
    return home or os.environ.get("HOME") or os.path.expanduser("~")


def codex_root(home: Optional[str] = None) -> str:
    return os.path.join(_home(home), ".codex", "sessions")


def claude_root(home: Optional[str] = None) -> str:
    return os.path.join(_home(home), ".claude", "projects")


def _codex_date_of(path: str) -> Optional[datetime]:
    name = os.path.basename(path)
    match = ROLLOUT_NAME.match(name)
    if not match:
        return None
    try:
        return datetime(int(match.group(1)), int(match.group(2)), int(match.group(3)),
                        tzinfo=timezone.utc)
    except ValueError:
        return None


def collect_codex_files(root: str, since: Optional[datetime], until: Optional[datetime]) -> List[str]:
    out: List[str] = []
    for base, _dirs, names in os.walk(root):
        for name in sorted(names):
            if not name.endswith(".jsonl"):
                continue
            full = os.path.join(base, name)
            stamp = _codex_date_of(full)
            if stamp is None:
                continue                       # not a rollout file; skip silently
            if since and stamp < since:
                continue
            if until and stamp > until + timedelta(days=1):
                continue
            out.append(full)
    return sorted(out)


def collect_claude_files(root: str, since: Optional[datetime] = None,
                         until: Optional[datetime] = None) -> List[str]:
    """Collect Claude Code session files.

    Claude session files are named by session UUID, not by date, so the window
    filter uses the file mtime as a proxy (disclosed here): files whose mtime
    cannot be read are kept — dropping them silently would hide data.
    """
    out: List[str] = []
    if not os.path.isdir(root):
        return out
    for base, _dirs, names in os.walk(root):
        for name in sorted(names):
            if not name.endswith(".jsonl"):
                continue
            full = os.path.join(base, name)
            if since is not None or until is not None:
                try:
                    mtime = datetime.fromtimestamp(os.path.getmtime(full), tz=timezone.utc)
                except OSError:
                    out.append(full)
                    continue
                if since and mtime < since:
                    continue
                if until and mtime > until + timedelta(days=1):
                    continue
            out.append(full)
    return out


def parse_date(text: str) -> datetime:
    """Parse a YYYY-MM-DD date; raises ValueError with a usable message."""
    if not isinstance(text, str):
        raise ValueError("dates must be YYYY-MM-DD strings")
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError("invalid date %r — use YYYY-MM-DD, e.g. 2026-09-01" % text)


def filter_by_date(paths: List[str], since: Optional[datetime],
                   until: Optional[datetime]):
    """Filter explicitly-listed files by their rollout filename date.

    Files whose names carry no parseable rollout date are kept: their window
    cannot be decided, and dropping them silently would hide data. The caller
    discloses how many were kept undated.
    """
    kept: List[str] = []
    skipped = 0
    undated = 0
    for path in paths:
        stamp = _codex_date_of(path)
        if stamp is None:
            kept.append(path)
            undated += 1
            continue
        if since and stamp < since:
            skipped += 1
            continue
        if until and stamp > until + timedelta(days=1):
            skipped += 1
            continue
        kept.append(path)
    return kept, skipped, undated


INVENTORY_SCHEMA = "verovo.runtime-inventory/1"


def _file_range(files: List[str]) -> tuple[Optional[str], Optional[str], int]:
    stamps = []
    for path in files:
        try:
            stamps.append(datetime.fromtimestamp(os.path.getmtime(path), tz=timezone.utc))
        except OSError:
            continue
    if not stamps:
        return None, None, 0
    return (min(stamps).isoformat(), max(stamps).isoformat(), len(stamps))


def inventory(since_days: Optional[int] = None, explicit_dir: Optional[str] = None,
              scan_all: bool = False, now: Optional[datetime] = None,
              since: Optional[datetime] = None, until: Optional[datetime] = None
              ) -> dict:
    result = discover(since_days=since_days, explicit_dir=explicit_dir,
                      scan_all=scan_all, now=now, since=since, until=until)
    rows = []
    for runtime in result.runtimes:
        earliest, latest, dated = _file_range(runtime.files)
        rows.append({
            "runtime": runtime.runtime,
            "supported": runtime.supported,
            "root": runtime.root,
            "status": "discovered" if runtime.files else (
                "unsupported" if not runtime.supported else "empty"),
            "file_count": len(runtime.files),
            "dated_file_count": dated,
            "earliest": earliest,
            "latest": latest,
            "files": list(runtime.files),
            "note": runtime.note,
        })
    return {
        "schema": INVENTORY_SCHEMA,
        "generated_at": (now or datetime.now(timezone.utc)).isoformat(),
        "window": {
            "since": since.isoformat() if since else None,
            "until": until.isoformat() if until else None,
            "all": bool(scan_all),
        },
        "runtimes": rows,
        "file_count": sum(row["file_count"] for row in rows),
        "discovered_runtimes": [row["runtime"] for row in rows if row["file_count"]],
        "boundary": (
            "Discovery is local and read-only. File presence does not prove complete usage, "
            "a supplier charge, invoice accuracy or business value."
        ),
    }


def discover(since_days: Optional[int] = None, explicit_dir: Optional[str] = None,
             scan_all: bool = False, now: Optional[datetime] = None,
             since: Optional[datetime] = None, until: Optional[datetime] = None
             ) -> DiscoveryResult:
    result = DiscoveryResult()
    since_window = None
    if since_days is not None and not scan_all:
        since_window = (now or datetime.now(timezone.utc)) - timedelta(days=since_days)
    lower = since or since_window

    # --- Codex: supported runtime ---
    root = explicit_dir or codex_root()
    if not os.path.isdir(root):
        result.runtimes.append(RuntimeFound(
            runtime="codex", supported=True, root=root,
            note="Codex sessions directory not found. Pass --dir <path> to point at rollout-*.jsonl files."))
    else:
        files = collect_codex_files(root, lower, until)
        note = ""
        if not files and (lower is not None or until is not None):
            note = "No rollout files in the selected window; try --days N, --since/--until, or --all."
        result.runtimes.append(RuntimeFound(
            runtime="codex", supported=True, root=root, files=files, note=note))

    # --- Claude Code: supported runtime (session JSONL under ~/.claude/projects) ---
    if not explicit_dir:
        croot = claude_root()
        cfiles = collect_claude_files(croot, lower, until)
        note = ""
        if not cfiles and (lower is not None or until is not None):
            note = "No Claude session files in the selected window (mtime proxy); try --days N, --since/--until, or --all."
        result.runtimes.append(RuntimeFound(
            runtime="claude", supported=True, root=croot, files=cfiles, note=note))
    return result
