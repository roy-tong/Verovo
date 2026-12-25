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

def cmd_settle(args) -> int:
    """Generate a settlement evidence bundle from effect-confirmed records."""
    try:
        bundle = settle_mod.generate_bundle(effects_path=args.effects, output_path=args.output, metadata={'period_start': args.period_start, 'period_end': args.period_end, 'evidence_level': args.evidence, 'provider': args.provider, 'offering': args.offering})
    except (ValueError, OSError) as e:
        print('error: %s' % e, file=sys.stderr)
        return 2
    print('Settlement bundle  → %s' % os.path.abspath(args.output))
    if args.statement and args.format == 'text':
        print()
        print(settle_mod.settlement_statement(bundle, price_per_unit=args.price, audit_cost=args.audit_cost))
    if args.statement and args.format == 'md':
        md_path = os.path.splitext(os.path.abspath(args.output))[0] + '-statement.md'
        md = settle_mod.statement_markdown(bundle, effects_path=args.effects, price_per_unit=args.price, audit_cost=args.audit_cost)
        with open(md_path, 'w', encoding='utf-8') as fh:
            fh.write(md)
        print('Settlement statement (VSS-1 one-pager) → %s' % md_path)
    if args.statement and args.format == 'html':
        html_path = os.path.splitext(os.path.abspath(args.output))[0] + '-statement.html'
        html = settle_mod.statement_html(bundle, effects_path=args.effects, price_per_unit=args.price, audit_cost=args.audit_cost)
        with open(html_path, 'w', encoding='utf-8') as fh:
            fh.write(html)
        print('Settlement statement (VSS-1 one-pager, HTML) → %s' % html_path)
    if args.statement and args.format == 'csv':
        csv_path = os.path.splitext(os.path.abspath(args.output))[0] + '-statement.csv'
        csv_text = settle_mod.settlement_csv(bundle, price_per_unit=args.price)
        with open(csv_path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(csv_text)
        print('Settlement line detail (finance CSV) -> %s' % csv_path)
    if args.verbose:
        print()
        print(settle_mod.bundle_report(bundle))
    return 0

def cmd_period_compare(args) -> int:
    """Two verified ledgers in, one honest delta out."""
    try:
        result = periods_mod.compare_periods(args.previous, args.current)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(periods_mod.compare_markdown(result))
    if args.out:
        try:
            with open(args.out, 'w', encoding='utf-8') as fh:
                fh.write(periods_mod.compare_markdown(result) + '\n')
        except OSError as exc:
            print('error: could not write compare: %s' % exc, file=sys.stderr)
            return 2
        print('Compare report → %s' % os.path.abspath(args.out))
    return 0

def cmd_tool_value(args) -> int:
    """Comparable task groups: success rate and cost per success, never call-share."""
    try:
        if bool(args.economics_case) == bool(args.file):
            raise ValueError('choose exactly one of --economics-case or --file')
        tasks = tool_value_mod.load_economics(args.economics_case) if args.economics_case else tool_value_mod.load_tasks(args.file, group_col=args.group_col, success_col=args.success_col, cost_col=args.cost_col, retry_col=args.retry_col)
        payload = tool_value_mod.analyze(tasks, value_per_success=args.value_per_success)
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else tool_value_mod.render(payload))
        return 0
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_tool_value_export(args) -> int:
    try:
        tasks = tool_value_mod.load_tasks(args.file, group_col=args.group_col, success_col=args.success_col, cost_col=args.cost_col, retry_col=args.retry_col)
        analysis = tool_value_mod.analyze(tasks)
        spec = json.loads(Path(args.design).read_text(encoding='utf-8'))
        document = experiment_export_mod.from_tool_value(tasks, analysis, args.file, spec, __version__)
        out = experiment_export_mod.write_new(document, args.out)
        print(json.dumps({'status': 'exported', 'schema': document['schema'], 'experiment_id': document['experiment_id'], 'observations': len(document['observations']), 'outcome': document['outcome']['status'], 'path': str(out)}, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_commerce_ledger(args) -> int:
    """Merchant-side measurement receipt for the agent-commerce chain."""
    schema_path = args.schema
    if not schema_path:
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        candidate = os.path.join(repo_root, 'schemas', 'commerce-profile.schema.json')
        if os.path.exists(candidate):
            schema_path = candidate
        else:
            print('error: no schema found next to this checkout; pass --schema /path/to/commerce-profile.schema.json', file=sys.stderr)
            return 2
    try:
        events = commerce_mod.load_events(args.events, outcomes_mod.load_schema(schema_path))
        orders = commerce_mod.load_orders(args.orders)
        payments = commerce_mod.load_payments(args.payments)
        receipt = commerce_mod.reconcile(events, orders, payments, policy_version=args.policy_version, inputs={'events': commerce_mod._sha256_of(args.events), 'orders': commerce_mod._sha256_of(args.orders), 'payments': commerce_mod._sha256_of(args.payments)})
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(commerce_mod.receipt_markdown(receipt))
    if args.json_out:
        try:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(receipt, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write receipt: %s' % exc, file=sys.stderr)
            return 2
        print('\nReceipt → %s' % os.path.abspath(args.json_out))
    return 0

def cmd_pnl_trees(args) -> int:
    """Organic / Paid trees, metered separately; ROAS inside Paid only."""
    try:
        orders = pnl_mod.load_channel_orders(args.orders)
        campaigns = pnl_mod.load_campaigns(args.campaigns) if args.campaigns else None
        report = pnl_mod.pnl_trees(orders, campaigns)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(pnl_mod.trees_markdown(report))
    return 0

def cmd_invoice_intake(args) -> int:
    """Extract local vendor invoice fields as an explicitly unreviewed draft."""
    try:
        result = invoice_mod.extract_invoice(args.file)
        if args.json:
            problem = _validate_output_paths([args.file], args.json)
            if problem:
                raise ValueError(problem)
            if os.path.exists(args.json) and (not args.force):
                raise ValueError('output already exists; pass --force to replace')
            with open(args.json, 'w', encoding='utf-8') as out:
                json.dump(result, out, ensure_ascii=False, indent=2)
                out.write('\n')
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_economics(args) -> int:
    """Compute a task-level economics case from a local, explicit case file."""
    try:
        case = economics_mod.load_case(args.case)
        result = economics_mod.evaluate(case)
        problem = _validate_output_paths([args.case], args.json, args.markdown)
        if problem:
            raise ValueError(problem)
        if args.json:
            with open(args.json, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=False, indent=2, allow_nan=False)
                fh.write('\n')
        if args.markdown:
            with open(args.markdown, 'w', encoding='utf-8') as fh:
                fh.write(economics_mod.report_markdown(result) + '\n')
        print(economics_mod.report_text(result) if args.details else economics_mod.business_report_text(result))
        if args.json:
            print('\nJSON -> %s' % os.path.abspath(args.json))
        if args.markdown:
            print('Markdown -> %s' % os.path.abspath(args.markdown))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
