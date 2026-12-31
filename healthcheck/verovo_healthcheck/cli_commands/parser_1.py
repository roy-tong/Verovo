from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shlex
import sys
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from verovo_healthcheck import __version__
from verovo_healthcheck import checks as checks_mod
from verovo_healthcheck import claude as claude_adapter
from verovo_healthcheck import codex as codex_adapter
from verovo_healthcheck import discover as discover_mod
from verovo_healthcheck import history as history_mod
from verovo_healthcheck import report_html as html_mod
from verovo_healthcheck import report_text as text_mod
from verovo_healthcheck import share as share_mod
from verovo_healthcheck import snapshot as snapshot_mod
from verovo_healthcheck import schema as schema_mod
from verovo_healthcheck import sdk_events as sdk_events_mod
from verovo_healthcheck import settle as settle_mod
from verovo_healthcheck import vendors as vendors_mod
from verovo_healthcheck import dispute as dispute_mod
from verovo_healthcheck import export as export_mod
from verovo_healthcheck import prepare as prepare_mod
from verovo_healthcheck import recovery as recovery_mod
from verovo_healthcheck import crosscheck as crosscheck_mod
from verovo_healthcheck import ledger as ledger_mod
from verovo_healthcheck import rulesdiff as rulesdiff_mod
from verovo_healthcheck import narrative as narrative_mod
from verovo_healthcheck import delivery as delivery_mod
from verovo_healthcheck import dashboard as dashboard_mod
from verovo_healthcheck import outcomes as outcomes_mod
from verovo_healthcheck import crm as crm_mod
from verovo_healthcheck import periods as periods_mod
from verovo_healthcheck import certify as certify_mod
from verovo_healthcheck import incrementality as inc_mod
from verovo_healthcheck import monitor as monitor_mod
from verovo_healthcheck import monitor_state as monitor_state_mod
from verovo_healthcheck import monitor_alerts as monitor_alerts_mod
from verovo_healthcheck import monitor_series as monitor_series_mod
from verovo_healthcheck import alert_resolution as alert_resolution_mod
from verovo_healthcheck import spend_forecast as spend_forecast_mod
from verovo_healthcheck import budget_control as budget_control_mod
from verovo_healthcheck import budget_recovery as budget_recovery_mod
from verovo_healthcheck import control_adapter as control_adapter_mod
from verovo_healthcheck import control_receipt as control_receipt_mod
from verovo_healthcheck import experiment_export as experiment_export_mod
from verovo_healthcheck import experiment_runner as experiment_runner_mod
from verovo_local_runner import run_process
from verovo_healthcheck import tool_value as tool_value_mod
from verovo_healthcheck import tool_metrics as tool_metrics_mod
from verovo_healthcheck import evidence_review as evidence_review_mod
from verovo_healthcheck import control_coverage as control_coverage_mod
from verovo_healthcheck import experiment_pairs as experiment_pairs_mod
from verovo_healthcheck import decision_utility as decision_utility_mod
from verovo_healthcheck import templates as templates_mod
from verovo_healthcheck import commerce as commerce_mod
from verovo_healthcheck import pnl as pnl_mod
from verovo_healthcheck import audit as audit_mod
from verovo_healthcheck import taxonomy as tax_mod
from verovo_healthcheck import policy as policy_mod
from verovo_healthcheck import benchmark as bench_mod
from verovo_healthcheck import console as console_mod
from verovo_healthcheck import drilldown as drilldown_mod
from verovo_healthcheck import decisions as decisions_mod
from verovo_healthcheck import scaffold as scaffold_mod
from verovo_healthcheck import review as review_mod
from verovo_healthcheck import task_economics as economics_mod
from verovo_healthcheck import invoice_intake as invoice_mod
from verovo_healthcheck import period_intake as period_mod
from verovo_healthcheck import cost_drivers as drivers_mod
from verovo_healthcheck import optimization as optimization_mod
from verovo_healthcheck import optimization_review as optimization_review_mod
from verovo_healthcheck import optimization_loop as optimization_loop_mod
from verovo_healthcheck import human_baseline as human_baseline_mod
from verovo_healthcheck import proof_export as proof_mod
from verovo_healthcheck import next_cli as next_cli_mod
from verovo_healthcheck import spend_action as spend_action_mod
from verovo_healthcheck import provider_contract as provider_contract_mod
from verovo_healthcheck import telemetry_adapter as telemetry_adapter_mod
from verovo_healthcheck import telemetry_identity as telemetry_identity_mod

def build_parser():
    [action, p_recovery, parser, provider_sub, sub] = _parser_section_1()
    [p_com] = _parser_section_2(action, p_recovery, sub)
    _parser_section_3(p_com, provider_sub, sub)
    return parser

def _parser_section_1():
    parser = argparse.ArgumentParser(prog='verovo', description='Verovo — local tools for AI service buyers to review charges and delivery against explicit criteria. Supported billing recounts, buyer reviews and developer diagnostics. Missing evidence stays unknown. No network, no upload.')
    parser.add_argument('--version', action='version', version='verovo-healthcheck %s' % __version__)
    sub = parser.add_subparsers(dest='cmd')
    p_provider = sub.add_parser('provider', help='validate Provider Manifests and compute local admission')
    provider_sub = p_provider.add_subparsers(dest='provider_action', required=True)
    p_provider_check = provider_sub.add_parser('check', help='validate one manifest without contacting the upstream engine')
    p_provider_check.add_argument('--manifest', required=True, help='Provider Manifest JSON')
    p_provider_check.add_argument('--json', metavar='PATH', help='write the admission result')
    p_provider_check.set_defaults(func=cmd_provider_check)
    p_spend = sub.add_parser('spend-actions', help='project an existing Audit Case into a line-level buyer worklist; never executes payment')
    p_spend.add_argument('--case', required=True, help='existing Audit Case JSON')
    p_spend.add_argument('--json', metavar='PATH', help='write the machine-readable action list')
    p_spend.add_argument('--markdown', metavar='PATH', help='write the human-readable action list')
    p_spend.add_argument('--json-only', action='store_true', help='print JSON instead of Markdown')
    p_spend.set_defaults(func=cmd_spend_actions)
    p_proof = sub.add_parser('proof', help='export and replay a Prove Anything period Proof Bundle')
    proof_sub = p_proof.add_subparsers(dest='proof_action', required=True)
    p_proof_export = proof_sub.add_parser('export', help='export canonical period evidence without modifying sources')
    p_proof_export.add_argument('--bundle', required=True, help='canonical period bundle with approved rule map')
    p_proof_export.add_argument('--out', required=True, help='new proof directory; never overwritten')
    p_proof_export.add_argument('--by', required=True, help='named proof reviewer')
    p_proof_export.add_argument('--classification', choices=('private', 'synthetic', 'public-redacted'), default='private')
    p_proof_export.add_argument('--contract-lock', default=None, metavar='JSON', help='buyer-signed self-contained contract-lock.json; uses locked contract, embeds raw source copies and hash chain for buyer seal')
    p_proof_export.set_defaults(func=cmd_proof)
    p_proof_replay = proof_sub.add_parser('replay', help='recompute inputs and canonical output without modifying proof')
    p_proof_replay.add_argument('proof_dir')
    p_proof_replay.add_argument('--bundle', required=False, help='canonical period bundle; omitted for self-contained first-party proofs')
    p_proof_replay.set_defaults(func=cmd_proof)
    p_pi = proof_sub.add_parser('init-contract', help='write an editable task-contract/1 draft for a period bundle to sign with buyer key')
    p_pi.add_argument('--bundle', required=True)
    p_pi.add_argument('--by', required=True)
    p_pi.add_argument('--out', required=True, help='new JSON file path (never overwritten)')
    p_pi.add_argument('--at', default='', help='explicit created_at timestamp (default current UTC)')
    p_pi.set_defaults(func=cmd_proof)
    p_pl = proof_sub.add_parser('lock', help='buyer signs task-contract.json into a self-contained contract-lock.json')
    p_pl.add_argument('--contract', required=True)
    p_pl.add_argument('--key', required=True, help='0600 local file containing 64-hex Ed25519 seed')
    p_pl.add_argument('--by', required=True)
    p_pl.add_argument('--out', required=True)
    p_pl.add_argument('--locked-at', default='')
    p_pl.add_argument('--valid-until', default='')
    p_pl.add_argument('--terms', default=None, help='optional JSON object of commercial terms signed inside lock')
    p_pl.set_defaults(func=cmd_proof)
    p_ps = proof_sub.add_parser('seal', help='buyer verifies and seals proof chain locally with buyer private key')
    p_ps.add_argument('proof_dir')
    p_ps.add_argument('--key', required=True)
    p_ps.add_argument('--expect-lock-sha256', default='', help='buyer-retained lock canonical digest to pin against')
    p_ps.set_defaults(func=cmd_proof)
    p_ptsa = proof_sub.add_parser('tsa-stamp', help='request RFC 3161 external TSA timestamp over buyer-sealed chain seal (network)')
    p_ptsa.add_argument('proof_dir')
    p_ptsa.add_argument('--tsa-url', required=True, help='RFC 3161 TSA endpoint URL (http/https)')
    p_ptsa.add_argument('--timeout', type=float, default=30.0)
    p_ptsa.add_argument('--force', action='store_true', help='replace an already-valid TSA token')
    p_ptsa.set_defaults(func=cmd_proof)
    p_pvc = proof_sub.add_parser('verify-chain', help='offline verify contract lock, receipt chain, buyer seal and optional TSA token')
    p_pvc.add_argument('proof_dir')
    p_pvc.add_argument('--trusted-key', action='append', default=None, help='trusted buyer public key hex (repeatable); pins signer identity')
    p_pvc.add_argument('--require-tsa', action='store_true', help='fail offline unless receipt-chain.tsr exists and verifies')
    p_pvc.add_argument('--tsa-cert-sha256', action='append', default=None, help='buyer-pinned TSA signing certificate SHA-256 hex (repeatable)')
    p_pvc.set_defaults(func=cmd_proof)
    p_review = sub.add_parser('review', help='review buyer charges and delivery as separate conclusions')
    source = p_review.add_mutually_exclusive_group(required=True)
    source.add_argument('--task', metavar='JSON', help='buyer task with criteria and relative evidence paths')
    source.add_argument('--sample', action='store_true', help='run the bundled synthetic buyer task')
    source.add_argument('--init', metavar='JSON', help='create an incomplete task template without overwriting')
    p_review.add_argument('--html', metavar='PATH', help='write a local offline review report')
    p_review.add_argument('--json', metavar='PATH', help='write traceable criteria, verdicts and source hashes')
    p_review.add_argument('--redacted', '--zero-payload', dest='redacted', action='store_true', help='zero-payload whitelist review JSON (HMAC refs, statuses, numeric values only)')
    p_review.add_argument('--redact-salt', default=None, help='buyer-local HMAC salt string')
    p_review.set_defaults(func=cmd_review)
    p_priv = sub.add_parser('inspect-privacy', help='scan an exported report, Proof Bundle or directory for local paths, PII, tokens and raw payload fields before sharing')
    p_priv.add_argument('path', metavar='PATH')
    p_priv.add_argument('--strict', action='store_true', help='also flag free-text reason/statement/note fields')
    p_priv.add_argument('--json', nargs='?', const=True, default=None, metavar='PATH', help='emit JSON report to stdout (no PATH) or write to PATH')
    p_priv.set_defaults(func=cmd_inspect_privacy)
    p_inv = sub.add_parser('invoice-intake', help='extract an unreviewed local invoice draft via optional invoice2data')
    p_inv.add_argument('--file', required=True, help='local PDF/image/text invoice')
    p_inv.add_argument('--json', metavar='PATH', help='write a source-linked draft JSON')
    p_inv.add_argument('--force', action='store_true', help='replace an existing output')
    p_inv.set_defaults(func=cmd_invoice_intake)
    p_drivers = sub.add_parser('drivers', help="break a case's cost into vendor/task/model/retry/allocation buckets; unknown dimensions stay not-recorded")
    p_drivers.add_argument('--case', required=True, help='task-economics case JSON')
    p_drivers.add_argument('--json', metavar='PATH', help='write machine-readable drivers')
    p_drivers.add_argument('--json-only', action='store_true', help='print JSON instead of Markdown')
    p_drivers.set_defaults(func=cmd_drivers)
    p_optimize = sub.add_parser('optimize', help='ROI-driven proposals plus optional scenario simulation; never auto-applied')
    p_optimize.add_argument('--case', required=True, help='task-economics case JSON')
    p_optimize.add_argument('--scenario', help='scenario JSON with explicit assumptions')
    p_optimize.add_argument('--json', metavar='PATH', help='write machine-readable proposals')
    p_optimize.add_argument('--markdown', metavar='PATH', help='write human-readable proposals')
    p_optimize.add_argument('--json-only', action='store_true', help='print JSON instead of Markdown')
    p_optimize.set_defaults(func=cmd_optimize)
    p_opt_verify = sub.add_parser('optimize-verify', help='review observed before/after cost and quality; keep/rollback advice is not causal attribution')
    p_opt_verify.add_argument('--baseline', required=True, help='baseline comparable task CSV/JSONL')
    p_opt_verify.add_argument('--final', required=True, help='post-action comparable task CSV/JSONL')
    p_opt_verify.add_argument('--contract', required=True, help='verovo.optimization-review/1 JSON')
    p_opt_verify.add_argument('--json', action='store_true')
    p_opt_verify.set_defaults(func=cmd_optimize_verify)
    p_opt_loop = sub.add_parser('optimize-loop', help='persistent local optimization reviews with explicit ticks; no daemon or external changes')
    loop_sub = p_opt_loop.add_subparsers(dest='loop_action', required=True)
    p_loop_create = loop_sub.add_parser('create')
    p_loop_create.add_argument('--contract', required=True, help='verovo.optimization-loop/1 JSON')
    p_loop_create.add_argument('--out', required=True, help='new local loop directory')
    p_loop_create.set_defaults(func=cmd_optimize_loop)
    for action in ('tick', 'status', 'pause', 'resume', 'strategy'):
        p_loop_action = loop_sub.add_parser(action)
        if action == 'strategy':
            p_loop_action.add_argument('--planning', default='{}', help='strategy planning document as JSON')
        p_loop_action.add_argument('--dir', required=True, help='existing local loop directory')
        p_loop_action.add_argument('--at', default='', help='current timezone-aware ISO timestamp')
        p_loop_action.set_defaults(func=cmd_optimize_loop)
    p_human = sub.add_parser('human-baseline', help='compare fully loaded human and agent costs for comparable accepted tasks')
    p_human.add_argument('--human', required=True, help='human task CSV/JSONL')
    p_human.add_argument('--agent', required=True, help='agent task CSV/JSONL')
    p_human.add_argument('--contract', required=True, help='verovo.human-baseline/1 JSON')
    p_human.add_argument('--json', action='store_true')
    p_human.set_defaults(func=cmd_human_baseline)
    p_experiment = sub.add_parser('experiment', help='run bounded local control/treatment tasks with process evidence')
    experiment_sub = p_experiment.add_subparsers(dest='experiment_action', required=True)
    p_experiment_run = experiment_sub.add_parser('run')
    p_experiment_run.add_argument('--contract', required=True, help='verovo.controlled-task-run/1 JSON')
    p_experiment_run.add_argument('--out', required=True, help='new local run directory')
    p_experiment_run.add_argument('--json', action='store_true')
    p_experiment_run.set_defaults(func=cmd_experiment)
    p_intake = sub.add_parser('intake', help='assemble a task-economics case from a local billing-period bundle (traces, bills, outcomes, optional invoices); unresolved rows are kept as open items')
    p_intake.add_argument('--bundle', required=True, help='bundle directory with manifest.json')
    p_intake.add_argument('--out', required=True, help='output directory for case and intake report')
    p_intake.add_argument('--force', action='store_true', help='replace existing outputs')
    p_intake.set_defaults(func=cmd_intake)
    p_econ = sub.add_parser('economics', help='compute task-level direct/shared cost, verified-success cost and ROI from a local case file (no network, no currency conversion)')
    p_econ.add_argument('--case', required=True, help='task-economics case JSON')
    p_econ.add_argument('--json', metavar='PATH', help='write machine-readable result')
    p_econ.add_argument('--markdown', metavar='PATH', help='write human-readable result')
    p_econ.add_argument('--details', action='store_true', help='show calculation rows, coverage and audit details in the terminal')
    p_econ.set_defaults(func=cmd_economics)
    p_check = sub.add_parser('check', help='check local agent logs (default)')
    _add_filter_args(p_check)
    p_check.add_argument('--html', metavar='PATH', default=None, help='HTML report path (default ./%s)' % DEFAULT_HTML)
    p_check.add_argument('--json', metavar='PATH', default=None, help='also write a full JSON export')
    p_check.add_argument('--share', metavar='PATH', default=None, help='write the sanitized share summary (.md or .json)')
    p_check.add_argument('--save-snapshot', metavar='PATH', nargs='?', const=True, default=None, help='save a snapshot for later `compare` (default name: verovo-snapshot-<date>.json)')
    p_check.add_argument('--no-history', action='store_true', help='do not append to the local run history')
    p_check.add_argument('--audit', action='store_true', help='enable increment/effect audit checks (HC-04/05/06: operation resolution, cache accounting, token stability)')
    p_check.add_argument('--sdk-events', metavar='PATH', default=None, help='cross-side pairing with @verovo/mcp SDK observations JSONL')
    p_check.add_argument('--export-otel', metavar='PATH', default=None, help='export report to OpenTelemetry metrics JSON')
    p_check.add_argument('--export-prometheus', metavar='PATH', default=None, help='export report to Prometheus text format')
    p_check.add_argument('--redacted', '--zero-payload', dest='redacted', action='store_true', help='zero-payload whitelist export (HMAC IDs, no prompts/paths/commands; writes only redacted JSON)')
    p_check.add_argument('--redact-salt', default=None, help='buyer-local HMAC salt string (or VEROVO_REDACT_SALT / local salt file)')
    p_check.set_defaults(func=cmd_check)
    p_sources = sub.add_parser('sources', help='inventory every permitted local runtime, optionally analyze each')
    _add_filter_args(p_sources)
    p_sources.add_argument('--check', action='store_true', help='run a complete healthcheck report for every discovered runtime')
    p_sources.add_argument('--out-prefix', default='verovo-source-report', help='report prefix; writes <prefix>-<runtime>.html|json')
    p_sources.add_argument('--no-history', action='store_true', help='do not append per-runtime runs to local history')
    p_sources.set_defaults(func=cmd_sources)
    p_demo = sub.add_parser('demo', help='run on a bundled synthetic session')
    p_demo.add_argument('--html', metavar='PATH', default=None)
    p_demo.add_argument('--json', metavar='PATH', default=None)
    p_demo.add_argument('--share', metavar='PATH', default=None)
    p_demo.add_argument('--save-snapshot', metavar='PATH', nargs='?', const=True, default=None, help='save a synthetic snapshot (try `compare` with it)')
    p_demo.add_argument('--no-history', action='store_true')
    p_demo.set_defaults(func=cmd_demo)
    p_cmp = sub.add_parser('compare', help='compare two snapshots, or one snapshot against a fresh run')
    p_cmp.add_argument('snapshots', nargs='+', metavar='SNAPSHOT', help='snapshot file(s): one (vs fresh run) or two (vs each other)')
    _add_filter_args(p_cmp)
    p_cmp.add_argument('--json', metavar='PATH', default=None, help='write the machine-readable comparison')
    p_cmp.add_argument('--no-history', action='store_true')
    p_cmp.set_defaults(func=cmd_compare)
    p_share = sub.add_parser('share', help='preview the sanitized summary from a report export; write it only with --out (preview-then-export)')
    p_share.add_argument('report', metavar='REPORT.json', help='a `check --json` / `demo --json` export')
    p_share.add_argument('--out', metavar='PATH', default=None, help='export after review (.md or .json); without it, nothing is written')
    p_share.set_defaults(func=cmd_share)
    p_val = sub.add_parser('validate', help='validate exported JSON (report/snapshot/compare) against its versioned schema')
    p_val.add_argument('paths', nargs='+', metavar='FILE')
    p_val.set_defaults(func=cmd_validate)
    p_responses = sub.add_parser('response-audit', help='compare Claude response usage snapshots across selected JSONL files; not a token or invoice total')
    p_responses.add_argument('paths', nargs='+', metavar='FILE.jsonl')
    p_responses.add_argument('--json', dest='json_out', default=None)
    p_responses.set_defaults(func=cmd_response_audit)
    p_input = sub.add_parser('inspect-input', help='identify JSONL format and the correct check entry point; not a conformance verdict')
    p_input.add_argument('path', metavar='FILE')
    p_input.add_argument('--json', dest='json_out', default=None)
    p_input.set_defaults(func=cmd_inspect_input)
    p_conf = sub.add_parser('conformance', help='verify a telemetry fixture against measurement invariants (PASS / FAIL / UNPROVABLE); --new-vector scaffolds a CI-valid external vector directory instead')
    p_conf.add_argument('--fixture', default=None, help="FMT-002 funnel-event JSONL (caller's telemetry data)")
    p_conf.add_argument('--metadata', default=None, help='optional sidecar metadata JSON (source, time_window, etc.)')
    p_conf.add_argument('--claims', default=None, help='optional observed-claims JSON for claim-evidence matching')
    p_conf.add_argument('--json', dest='json_out', default=None, help='write machine-readable JSON results here')
    p_conf.add_argument('--require', default='', help='comma-separated invariant ids that must be PROVEN')
    p_conf.add_argument('--new-vector', metavar='NAME', default=None, dest='new_vector', help='scaffold a new external vector directory under --out (default conformance/vectors/external/); valid FMT-002 as generated')
    p_conf.add_argument('--out', default=None, help='output root for --new-vector')
    p_conf.add_argument('--by', default=None, help='contributor credit for the scaffolded README')
    p_conf.set_defaults(func=cmd_conformance)
    p_settle = sub.add_parser('settle', help='generate a settlement evidence bundle for outcome-based billing')
    p_settle.add_argument('--effects', required=True, help='path to effect-confirmed JSONL')
    p_settle.add_argument('--output', required=True, help='output JSON path')
    p_settle.add_argument('--provider', default='', help='provider identifier')
    p_settle.add_argument('--offering', default='', help='offering identifier')
    p_settle.add_argument('--period-start', help='billing period start (ISO 8601)')
    p_settle.add_argument('--period-end', help='billing period end (ISO 8601)')
    p_settle.add_argument('--evidence', choices=['none', 'v2_ablation', 'v4_holdout'], default='none', help='incrementality evidence level')
    p_settle.add_argument('--format', choices=['text', 'md', 'html', 'csv'], default='text', help='statement rendering: terminal text, VSS-1 one-pager (md/html), or line-level finance CSV (written next to --output)')
    p_settle.add_argument('--statement', '-s', action='store_true', help='print the negotiable two-line settlement statement (COMMERCIAL 5.1: both directions, netted)')
    p_settle.add_argument('--price', type=float, default=None, help='price per billable unit, for the dollar variance and payback')
    p_settle.add_argument('--audit-cost', type=float, default=None, dest='audit_cost', help='cost of the audit, to compute months-to-payback')
    p_settle.add_argument('--verbose', '-v', action='store_true', help='print human-readable report after generation')
    p_settle.set_defaults(func=cmd_settle)
    p_recount = sub.add_parser('recount', help="Tier 1: apply a vendor's own published billing rules to your counts-only export (findings cite rules the vendor published)")
    p_recount.add_argument('--export', metavar='PATH', default=None, help='counts-only CSV export (7 columns, 5 required)')
    p_recount.add_argument('--sample', action='store_true', help='run the bundled 5-row synthetic export instead of --export (defaults to the zendesk rule set)')
    p_recount.add_argument('--vendor', default=None, help="which vendor's rules to apply: %s" % ', '.join((v['id'] for v in vendors_mod.list_vendors())))
    p_recount.add_argument('--json', dest='json_out', metavar='PATH', default=None, help='write the machine-readable recount here')
    p_recount.add_argument('--list-vendors', action='store_true', help="show the registry with each rule's source and confidence")
    p_recount.add_argument('--inspect', action='store_true', help='print the column mapping and stop before producing any number, so a wrong mapping cannot be misread as a finding')
    p_recount.add_argument('--contract', metavar='JSON', default=None, help='buyer contract overlay (outcome standard). Its findings are listed as a separate outcome lane — renewal leverage, never netted into the claim')
    p_recount.set_defaults(func=cmd_recount)
    p_dispute = sub.add_parser('dispute', help="build the negotiable Dispute & Recovery Pack: cover letter, Tier 1 recount under the vendor's own rules, Tier 2 under ours")
    p_dispute.add_argument('--export', metavar='PATH', required=True, help='counts-only CSV export from your helpdesk')
    p_dispute.add_argument('--vendor', required=True, help="which vendor's rules to apply: %s" % ', '.join((v['id'] for v in vendors_mod.list_vendors())))
    p_dispute.add_argument('--effects', metavar='PATH', default=None, help='optional effect-confirmed JSONL for the Tier 2 line')
    p_dispute.add_argument('--out', metavar='DIR', default='dispute-pack', help='output directory (default ./dispute-pack)')
    p_dispute.add_argument('--price', type=float, default=None, help="price per resolution; defaults to the vendor's published rate")
    p_dispute.add_argument('--audit-cost', type=float, default=None, dest='audit_cost', help='cost of producing this pack, for the payback line')
    p_dispute.add_argument('--period-start', default=None)
    p_dispute.add_argument('--period-end', default=None)
    p_dispute.add_argument('--contract', metavar='JSON', default=None, help='buyer contract overlay (outcome standard); rendered as a separate outcome lane, never part of the claim')
    p_dispute.add_argument('--buyer', default=None, help='name to sign the cover letter with')
    p_dispute.set_defaults(func=cmd_dispute)
    p_prepare = sub.add_parser('prepare', help='map a native Intercom/Zendesk export onto the canonical columns; judgement columns stay empty for human review (no verdicts)')
    p_prepare.add_argument('--export', metavar='PATH', required=True, help='native vendor export CSV')
    p_prepare.add_argument('--vendor', required=True, help="which vendor's registry entry to prepare against: %s" % ', '.join((v['id'] for v in vendors_mod.list_vendors())))
    p_prepare.add_argument('--out', metavar='PATH', default='prepared-export.csv', help='canonical skeleton path (default ./prepared-export.csv)')
    p_prepare.add_argument('--inspect', action='store_true', help='print the alignment report only; write nothing')
    p_prepare.set_defaults(func=cmd_prepare)
    p_recovery = sub.add_parser('recovery', help='join vendor concessions to the disputed lines: the realized-value ledger, counted separately from the claim')
    p_recovery.add_argument('--pack', metavar='JSON', required=True, help='a `dispute` pack (dispute-pack.json)')
    p_recovery.add_argument('--confirmations', metavar='CSV', required=True, help='concessions CSV: conversation_id,status,confirmed_date,amount,evidence_ref[,note]')
    p_recovery.add_argument('--out', metavar='DIR', default='recovery-ledger', help='output directory (default ./recovery-ledger)')
    return (action, p_recovery, parser, provider_sub, sub)
