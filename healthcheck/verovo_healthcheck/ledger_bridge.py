"""Lazy CLI bridge from `verovo` to `buyer_ledger.cli`.

Keeps `verovo_healthcheck` offline (no network or process-spawning imports).
"""

import importlib
import sys
from pathlib import Path
from typing import Optional, Sequence

LEDGER_COMMANDS = frozenset({
    "ledger",
    "contract",
    "bill-candidate",
    "handoff",
    "close",
    "usage",
    "usage-replay",
    "alloc",
    "acceptance",
    "reproduce",
})


def _load_ledger_cli():
    """Import `buyer_ledger.cli` from site-packages or a sibling source checkout."""
    try:
        return importlib.import_module("buyer_ledger.cli")
    except ModuleNotFoundError as exc:
        if exc.name not in ("buyer_ledger", "buyer_ledger.cli"):
            raise
    source_dir = Path(__file__).resolve().parents[2] / "buyer-ledger"
    if (source_dir / "buyer_ledger" / "cli.py").is_file():
        src_str = str(source_dir)
        if src_str not in sys.path:
            sys.path.insert(0, src_str)
        return importlib.import_module("buyer_ledger.cli")
    return None


def maybe_dispatch(argv: Sequence[str]) -> Optional[int]:
    """Dispatch ledger subcommands to `buyer_ledger.cli:main`, else return None."""
    if not argv or argv[0] not in LEDGER_COMMANDS:
        return None
    if argv[0] == "ledger":
        forwarded = list(argv[1:])
    elif argv[0] == "usage-replay":
        forwarded = ["usage", "replay", *argv[1:]]
    else:
        forwarded = list(argv)
    cli_mod = _load_ledger_cli()
    if cli_mod is None:
        print(
            "buyer_ledger is not available in this environment. "
            "Install verovo-buyer-ledger (or the unified verovo package) to run this command.",
            file=sys.stderr,
        )
        return 2
    try:
        rc = cli_mod.main(forwarded)
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        if exc.code is None:
            return 0
        print(str(exc.code), file=sys.stderr)
        return 1
    return 0 if rc is None else int(rc)
