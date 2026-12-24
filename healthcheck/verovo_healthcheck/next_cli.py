"""Subcommand handlers and parsers for the v-next Verovo iteration train.

Kept separate from cli.py so the CLI file-size ratchet only shrinks.
Registered by cli.build_parser; cmd_proof stays in cli.py for shared dispatch.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from verovo_local_runner import run_process

from . import export as export_mod
from . import family_economics as family_economics_mod
from . import incrementality as inc_mod
from . import optimization as optimization_mod
from . import pool_settle as pool_settle_mod
from . import proof_export as proof_mod
from . import provider_contract as provider_contract_mod
from . import report_html as html_mod
from . import tool_value as tool_value_mod


def cmd_route_bench(args) -> int:
    try:
        case = tool_value_mod.load_route_case(args.case)
        tariffs = tool_value_mod.load_tariffs(args.tariffs) if args.tariffs else None
        payload = tool_value_mod.route_bench(
            case, tariffs=tariffs, iterations=args.iterations, seed=args.seed)
        rendered = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.json:
            Path(args.json).write_text(rendered, encoding="utf-8")
        if args.html:
            Path(args.html).write_text(html_mod.route_bench_html(payload), encoding="utf-8")
        print(rendered, end="")
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


def cmd_route_compile(args) -> int:
    try:
        benchmark = json.loads(Path(args.case).read_text(encoding="utf-8"))
        policy = json.loads(Path(args.policy).read_text(encoding="utf-8")) if args.policy else {}
        profile = optimization_mod.compile_routing_profile(
            benchmark, policy, activate_by=args.activate_by or "")
        rendered = json.dumps(profile, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with Path(args.out).open("x", encoding="utf-8") as handle:
            handle.write(rendered)
        print(rendered, end="")
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


def cmd_content_audit(args) -> int:
    from .cli import _emit_projection
    try:
        return _emit_projection(
            inc_mod.content_audit(
                inc_mod.load_content_case(args.case),
                process_runner=run_process if args.run_removals else None),
            inc_mod.render_content_audit, args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


def cmd_pool_settle(args) -> int:
    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        result = pool_settle_mod.settle(case)
        rendered = pool_settle_mod.canonical(result) + "\n"
        if args.out:
            with Path(args.out).open("x", encoding="utf-8") as handle:
                handle.write(rendered)
        print(rendered, end="")
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


def cmd_family_period(args) -> int:
    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        report = family_economics_mod.analyze_first_party_period(case)
        proof = None
        if args.proof_out:
            proof = proof_mod.export_first_party_proof(
                case, args.proof_out, by=args.by or "", classification=args.classification)
        payload = {"report": report, "proof": proof} if proof else report
        rendered = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.json:
            Path(args.json).write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 0
    except (proof_mod.ProofExportError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


def cmd_provider_diagnostic(args) -> int:
    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        document = provider_contract_mod.build_distribution_diagnostic(
            case, args.provider, authorized_by=args.authorized_by or "")
        export_mod.write_distribution_diagnostic(document, args.json, args.html)
        print(json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


def register(sub, provider_sub) -> None:
    p_provider_diagnostic = provider_sub.add_parser(
        "diagnostic", help="export an authorized blinded five-stage provider diagnostic")
    p_provider_diagnostic.add_argument("--case", required=True, help="verovo.provider-diagnostic-input/1 JSON")
    p_provider_diagnostic.add_argument("--provider", required=True)
    p_provider_diagnostic.add_argument("--authorized-by", required=True, help="named buyer authorizer")
    p_provider_diagnostic.add_argument("--json", required=True, metavar="PATH")
    p_provider_diagnostic.add_argument("--html", metavar="PATH")
    p_provider_diagnostic.set_defaults(func=cmd_provider_diagnostic)

    p_family = sub.add_parser("family-period", help="compile and optionally prove a first-party OVO growth period")
    p_family.add_argument("--case", required=True, help="verovo.first-party-period/1 JSON")
    p_family.add_argument("--json", metavar="PATH", help="write the computed period result")
    p_family.add_argument("--proof-out", metavar="DIR", help="export a new offline ovo.proof/1 directory")
    p_family.add_argument("--by", help="named proof reviewer; required with --proof-out")
    p_family.add_argument("--classification", choices=("private", "synthetic"), default="private")
    p_family.set_defaults(func=cmd_family_period)

    p_route = sub.add_parser("route-bench", help="compare commercial search/scrape API tiers on priced, accepted tasks")
    p_route.add_argument("--case", required=True, help="verovo.route-bench/1 JSON")
    p_route.add_argument("--tariffs", help="override the packaged search/scrape tariff registry")
    p_route.add_argument("--iterations", type=int, default=10000)
    p_route.add_argument("--seed", type=int, default=20261223)
    p_route.add_argument("--json", metavar="PATH", help="write the self-contained JSON comparison")
    p_route.add_argument("--html", metavar="PATH", help="write the self-contained HTML comparison")
    p_route.set_defaults(func=cmd_route_bench)

    p_compile = sub.add_parser("route-compile", help="compile a draft or named-active verovo.routing-profile/1")
    p_compile.add_argument("--case", required=True, help="verovo.route-bench/1 JSON")
    p_compile.add_argument("--policy", help="routing budget/certification policy JSON")
    p_compile.add_argument("--out", required=True, help="new profile path; existing files are never overwritten")
    p_compile.add_argument("--activate-by", help="named human activator; omit to emit a draft")
    p_compile.set_defaults(func=cmd_route_compile)

    p_content = sub.add_parser("content-audit", help="census content sources and replay stratified same-origin removals")
    p_content.add_argument("--case", required=True, help="verovo.content-audit-input/1 JSON")
    p_content.add_argument("--json", action="store_true")
    p_content.add_argument("--markdown", default=None)
    p_content.add_argument("--run-removals", action="store_true",
                           help="execute authorized local removal_jobs for sampled clusters")
    p_content.set_defaults(func=cmd_content_audit)

    p_pool = sub.add_parser("pool-settle", help="recompute a fixed-pool three-ledger trial settlement in integer minor units")
    p_pool.add_argument("--case", required=True, help="verovo.pool-settlement-input/1 JSON")
    p_pool.add_argument("--out", metavar="PATH", help="new canonical JSON output; never overwritten")
    p_pool.set_defaults(func=cmd_pool_settle)
