"""Unified 8-Group CLI Grammar & Single-Binary Router for Verovo.

Unifies `verovo` (66 commands) and `verovo-ledger` (27 commands) + Proof Bundle verification
into 8 human-friendly domain groups while keeping `verovo` (no args -> `check`),
all legacy flat commands, and `verovo-ledger` 100% backward compatible.
"""
from __future__ import annotations

import sys
from typing import Dict, List, Optional, Sequence, Tuple

from . import __version__

TOP_HELP = """usage: verovo [--version] <group> <action> [options]

Verovo v{version} — AI Economic Verification, Buyer Ledger & Zero-Payola Directory (100% Local, Zero Upload)

Core Domain Groups (run `verovo <group> --help` for subcommands):
  check       30s local AI log checkup (Claude Code / Codex / OTel), recount, drilldown & redacted share card
  ledger      Unified buyer billing ledger & period close (absorbs `verovo-ledger`: import, close, reconcile, dispute)
  cpao        Task & delivery economics: full-cost CPAO, retry/waste drivers, human-baseline & >=70% margin review
  proof       Offline `ovo.proof/1` Proof Bundle verification, period export & third-party reproduction packs
  bench       Zero-payola directory benchmarks: `route` (search/scrape/API tiers) & `content` (source attribution & pool-settle)
  optimize    Evidence-backed cost/routing proposals, before/after verification & budget monitors (never auto-applied)

Console & Diagnostics:
  serve       Compose or serve the plain-language buyer verification console (`verovo console` / `:8788`)
  demo        Run zero-network checkup on a bundled synthetic session
  dev         Internal conformance, schema validation, rules-diff & adapter selftests

Quickstart:
  verovo                             # Default: scan permitted local AI coding logs
  verovo ledger close --help         # Monthly vendor invoice vs telemetry reconciliation
  verovo bench route --help          # Compare commercial API tiers on accepted tasks

Tip: Use `verovo --help-all` to list all 66+ flat healthcheck commands.
"""

GROUP_HELPS: Dict[str, str] = {
    "check": """usage: verovo check [scan|sources|recount|drilldown|share|response-audit|inspect-input|compare] [options]

Developer 30-second local AI log checkup & single-row audit replay:
  (default)       Check local Claude Code / Codex / OTel logs (same as `verovo check ...`)
  sources         Inventory permitted local runtimes and optionally analyze each
  recount         Deterministic event-level token & cache-tier recount
  drilldown       Replay ONE finding step-by-step with the exact re-run command
  share           Preview or export a sanitized summary (zero prompts or paths)
  compare         Compare two snapshots or one snapshot against a fresh run
  response-audit  Compare Claude response usage snapshots across JSONL files
  inspect-input   Identify JSONL format and recommended check entry point
""",
    "ledger": """usage: verovo ledger <init|import|parse|close|reconcile|dispute|recovery|spend-actions|invoice-intake|crosscheck|report|status> [options]

Unified Buyer Billing Ledger & Monthly Close (unifies `verovo` + `verovo-ledger`):
  init            Initialize SQLite buyer ledger
  import          Import vendor billing CSV / browser exports
  parse           Parse registered billing documents deterministically
  close           Assemble & map monthly BuyerCloseCase (`run-close` for single-JSON Decimal close)
  reconcile       Reconcile a billing period against internal telemetry
  dispute         Generate an evidence-backed vendor billing dispute pack
  recovery        Track credits, refunds, and disputed charge outcomes
  spend-actions   Project an audit case into a line-level buyer worklist (never auto-pays)
  invoice-intake  Extract local invoice draft fields for human review
  crosscheck      Cross-check usage telemetry against vendor invoice lines
  report          Render period reconciliation report
  status          Inspect buyer ledger status
""",
    "cpao": """usage: verovo cpao <intake|eval|drivers|human-baseline|delivery|outcomes|review|family-period> [options]

Delivery Economics & Verified Business-Outcome Costing (CPAO):
  intake          Assemble a task-economics case from traces, bills & outcomes
  eval            Compute direct/shared cost, verified-success CPAO & ROI
  drivers         Break cost into vendor / task / model / retry / allocation buckets
  human-baseline  Compare fully loaded human vs agent cost on comparable accepted tasks
  delivery        Verify task delivery criteria separately from billing totals
  outcomes        Join or inspect verified business outcomes
  review          Review buyer charges and delivery as separate conclusions
  family-period   Compile first-party OVO growth period economics
""",
    "proof": """usage: verovo proof <export|replay|verify|reproduce|certify> [options]

Offline Proof Bundle & Reproducible Period Verification:
  export     Export a `ovo.proof/1` period Proof Bundle (`verovo proof export`)
  replay     Replay and verify an exported Proof Bundle against original inputs (`verovo proof replay`)
  verify     Verify a verification package (`verovo verify`)
  reproduce  Build a third-party reproducible period verification bundle
  certify    Evaluate period certification readiness gates
""",
    "bench": """usage: verovo bench <route|route-compile|content|pool-settle|tool-value|provider> [options]

Zero-Payola Tool Routing & Content Source Value Directory:
  route          Compare commercial search/scrape/model API tiers on priced accepted tasks (`route-bench`)
  route-compile  Compile a `verovo.routing-profile/1` from measured benchmark evidence
  content        Census content sources & replay stratified removals (`content-audit`)
  pool-settle    Recompute fixed-pool three-ledger trial settlement in integer minor units
  tool-value     Evaluate marginal tool contribution across accepted tasks
  provider       Validate Provider Manifests and compute local admission
""",
    "optimize": """usage: verovo optimize <propose|verify|loop|budget|monitor> [options]

ROI-Driven Cost Optimization & Guardrail Monitoring (never auto-mutates production):
  propose  Generate ROI-driven routing/caching proposals (`verovo optimize`)
  verify   Review observed before/after cost & quality (`optimize-verify`)
  loop     Run explicit tick of persistent local optimization review (`optimize-loop`)
  budget   Evaluate budget thresholds & recovery recommendations
  monitor  Run local spend & anomaly monitor tick
""",
    "dev": """usage: verovo dev <selftest|conformance|validate|rules-diff|history|trend> [options]

Internal Conformance, Schema Validation & Diagnostic Utilities:
  selftest     Verify adapters and checks on bundled fixtures
  conformance  Verify a telemetry fixture against measurement invariants
  validate     Validate exported JSON against its versioned schema
  rules-diff   Compare vendor pricing/counting rule versions
  history      Show local checkup run history
  trend        Aggregate run history into weekly/monthly trends
""",
}

# Maps (group, subcommand) -> flat argv prefix (for healthcheck or ledger_bridge)
_GROUP_TO_FLAT: Dict[Tuple[str, str], List[str]] = {
    ("check", "scan"): ["check"],
    ("check", "sources"): ["sources"],
    ("check", "recount"): ["recount"],
    ("check", "drilldown"): ["drilldown"],
    ("check", "share"): ["share"],
    ("check", "compare"): ["compare"],
    ("check", "response-audit"): ["response-audit"],
    ("check", "inspect-input"): ["inspect-input"],
    # Healthcheck-owned billing commands exposed seamlessly under `verovo ledger <subcmd>`
    ("ledger", "dispute"): ["dispute"],
    ("ledger", "recovery"): ["recovery"],
    ("ledger", "spend-actions"): ["spend-actions"],
    ("ledger", "invoice-intake"): ["invoice-intake"],
    ("ledger", "crosscheck"): ["crosscheck"],
    ("ledger", "run-close"): ["run-close"],
    # CPAO group
    ("cpao", "intake"): ["intake"],
    ("cpao", "eval"): ["economics"],
    ("cpao", "economics"): ["economics"],
    ("cpao", "drivers"): ["drivers"],
    ("cpao", "human-baseline"): ["human-baseline"],
    ("cpao", "delivery"): ["delivery"],
    ("cpao", "outcomes"): ["outcomes"],
    ("cpao", "review"): ["review"],
    ("cpao", "family-period"): ["family-period"],
    # Proof group (`export` and `replay` pass straight through to `verovo proof {export,replay}`)
    ("proof", "verify"): ["verify"],
    ("proof", "reproduce"): ["reproduce"],
    ("proof", "certify"): ["certify"],
    # Bench group
    ("bench", "route"): ["route-bench"],
    ("bench", "route-bench"): ["route-bench"],
    ("bench", "route-compile"): ["route-compile"],
    ("bench", "content"): ["content-audit"],
    ("bench", "content-audit"): ["content-audit"],
    ("bench", "pool-settle"): ["pool-settle"],
    ("bench", "tool-value"): ["tool-value"],
    ("bench", "provider"): ["provider"],
    # Optimize group
    ("optimize", "propose"): ["optimize"],
    ("optimize", "verify"): ["optimize-verify"],
    ("optimize", "loop"): ["optimize-loop"],
    ("optimize", "budget"): ["budget"],
    ("optimize", "monitor"): ["monitor"],
    # Dev group
    ("dev", "selftest"): ["selftest"],
    ("dev", "conformance"): ["conformance"],
    ("dev", "validate"): ["validate"],
    ("dev", "rules-diff"): ["rules-diff"],
    ("dev", "history"): ["history"],
    ("dev", "trend"): ["trend"],
}

_TOP_DIALECT_ALIASES: Dict[str, List[str]] = {
    "verify-proof": ["verify"],
    "verify-delivery": ["delivery"],
    "serve": ["console"],
}

# Groups that ALREADY exist as legacy flat commands when invoked with `--flag` directly
_DUAL_FLAT_GROUPS = frozenset({"check", "proof", "optimize"})


def render_top_help() -> str:
    return TOP_HELP.format(version=__version__)


def preprocess_cli_argv(
    raw_argv: Sequence[str],
) -> Tuple[Optional[int], List[str]]:
    """Handle 8-group `--help` and rewrite grouped `verovo <group> <subcmd>` argv."""
    argv = list(raw_argv)
    if not argv:
        # Preserve Verovo's zero-arg `verovo` -> `verovo check` default contract
        return None, argv
    if argv in (["-h"], ["--help"], ["help"]):
        sys.stdout.write(render_top_help())
        return 0, argv
    if argv == ["--help-all"]:
        return None, ["--help"]

    head = argv[0]
    tail = argv[1:]

    if head in GROUP_HELPS:
        if tail and tail[0] in ("-h", "--help", "help"):
            sys.stdout.write(GROUP_HELPS[head])
            return 0, argv
        if not tail and head not in _DUAL_FLAT_GROUPS:
            sys.stdout.write(GROUP_HELPS[head])
            return 0, argv
        if tail and not tail[0].startswith("-"):
            sub = tail[0]
            sub_rest = tail[1:]
            mapped = _GROUP_TO_FLAT.get((head, sub))
            if mapped is not None:
                return None, mapped + sub_rest
            # Note: `verovo ledger <buyer_ledger_subcmd>` intentionally falls through untouched
            # to `ledger_bridge.maybe_dispatch(["ledger", ...])`!

    if head in _TOP_DIALECT_ALIASES:
        return None, _TOP_DIALECT_ALIASES[head] + tail

    return None, argv
