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

def cmd_recovery(args) -> int:
    """Join vendor concessions to the disputed lines: the realized-value table."""
    try:
        ledger = recovery_mod.build_ledger(args.pack, args.confirmations)
    except recovery_mod.RecoveryError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    paths = recovery_mod.write_ledger(ledger, args.out)
    t = ledger['totals']
    print('Recovery ledger')
    print('=' * 50)
    print('disputed lines:    %d' % t['disputed_lines'])
    print('claimed:           %s %s' % (ledger.get('currency') or '', t['claimed']))
    print('realized:          %s %s  (credited + paid)' % (ledger.get('currency') or '', t['realized']))
    print('outstanding:       %s %s' % (ledger.get('currency') or '', t['outstanding']))
    if ledger['unmatched']:
        print('unmatched rows:    %d (listed in the ledger, never counted)' % len(ledger['unmatched']))
    print()
    print('ledger CSV → %s' % os.path.abspath(paths['csv']))
    print('ledger MD  → %s' % os.path.abspath(paths['markdown']))
    return 0

def cmd_crosscheck(args) -> int:
    """Put the export and the billing ledger side by side; name disagreements."""
    try:
        export = vendors_mod.load_export(args.export)
        rows = crosscheck_mod.load_ledger(args.ledger)
        result = crosscheck_mod.crosscheck(export, rows, args.vendor)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(crosscheck_mod.crosscheck_report(result))
    if args.json_out:
        try:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write crosscheck export: %s' % exc, file=sys.stderr)
            return 2
        print('\nCrosscheck export → %s' % os.path.abspath(args.json_out))
    return 0

def cmd_rules_diff(args) -> int:
    """Diff two vendor-rules snapshots; exit 1 on a material change."""
    try:
        old_doc = rulesdiff_mod.load_rules(args.old)
        new_doc = rulesdiff_mod.load_rules(args.rules) if args.rules else vendors_mod._RULES
        result = rulesdiff_mod.diff_rules(old_doc, new_doc)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(rulesdiff_mod.rules_diff_report(result))
    if args.json_out:
        try:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write diff export: %s' % exc, file=sys.stderr)
            return 2
    return 1 if result['material'] else 0

def cmd_narrative(args) -> int:
    """Two-step narrative: emit the prompt, then check the model's draft.

    The package never runs a model (offline discipline). Step 1 writes the
    prompt built from the pack; you run your own model command on it. Step 2
    checks every number in the draft against the pack — any invented or
    rounded number refuses the draft and the rule-based template ships.
    """
    try:
        pack = dashboard_mod.load_document(args.pack)
        if pack.get('schema') != 'verovo.commercial/dispute-pack':
            print('error: narrative needs a dispute pack (dispute-pack.json)', file=sys.stderr)
            return 2
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if args.emit_prompt:
        prompt = narrative_mod.build_prompt(pack, args.audience)
        try:
            with open(args.emit_prompt, 'w', encoding='utf-8') as fh:
                fh.write(prompt + '\n')
        except OSError as exc:
            print('error: could not write prompt: %s' % exc, file=sys.stderr)
            return 2
        print('Prompt (%s) → %s' % (args.audience, os.path.abspath(args.emit_prompt)))
        print('next: run your own model command on it, then --check-draft.')
        return 0
    draft = None
    if args.check_draft:
        try:
            with open(args.check_draft, 'r', encoding='utf-8') as fh:
                draft = fh.read()
        except OSError as exc:
            print('error: cannot read draft: %s' % exc, file=sys.stderr)
            return 2
    (text, source, violations) = narrative_mod.render_or_draft(pack, draft, args.audience)
    if args.out:
        try:
            with open(args.out, 'w', encoding='utf-8') as fh:
                fh.write(text + '\n')
        except OSError as exc:
            print('error: could not write narrative: %s' % exc, file=sys.stderr)
            return 2
        print('Narrative (%s) → %s' % (source, os.path.abspath(args.out)))
    else:
        print(text)
    if violations:
        print()
        print('LLM draft REFUSED — numbers not present in the pack: %s' % ', '.join(violations[:8]), file=sys.stderr)
        print('shipped the rule-based template instead. The model never touches the numbers.', file=sys.stderr)
    return 0

def cmd_cm_ledger(args) -> int:
    """Contribution Margin ledger — the monthly operating-review basis."""
    try:
        orders = pnl_mod.load_channel_orders(args.orders)
        costs = pnl_mod.load_costs(args.costs)
        report = pnl_mod.contribution_margin(orders, costs, period_label=args.period or '')
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(pnl_mod.cm_markdown(report))
    return 0

def cmd_demand_audit(args) -> int:
    """Channel potential vs operator performance -> Launch/Watch/Not ready."""
    try:
        thresholds = audit_mod.load_thresholds(args.thresholds)
        measurements = audit_mod.load_measurements(args.measurements)
        result = audit_mod.audit_channel(measurements, thresholds, channel=args.channel or '')
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(audit_mod.audit_markdown(result))
    return 0

def cmd_benchmark_export(args) -> int:
    """Export the anonymous cross-brand benchmark; verify before sharing."""
    try:
        rows = bench_mod.load_brand_rows(args.rows)
        doc = bench_mod.export_benchmark(rows, min_brands=args.min_brands, taxonomy_version=args.taxonomy_version or '', method_ref=args.method_ref or '')
        violations = bench_mod.verify_benchmark(doc)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if violations:
        print('error: benchmark failed its own anonymisation check:', file=sys.stderr)
        for v in violations:
            print('  %s' % v, file=sys.stderr)
        return 2
    print(bench_mod.benchmark_markdown(doc))
    if args.out:
        try:
            with open(args.out, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            print('error: could not write benchmark: %s' % exc, file=sys.stderr)
            return 2
        print('\nBenchmark → %s' % os.path.abspath(args.out))
    return 0

def cmd_provider_check(args) -> int:
    try:
        output_error = _validate_output_paths([args.manifest], args.json)
        if output_error:
            raise ValueError(output_error)
        result = provider_contract_mod.load_manifest(args.manifest)
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
        if args.json:
            Path(args.json).write_text(rendered, encoding='utf-8')
        print(rendered, end='')
        return 0
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
