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

def cmd_monitor(args) -> int:
    """Continuous spend observation: local baseline and anomalies, never a block."""
    try:
        if args.monitor_action == 'series':
            scope = {key: getattr(args, key) for key in ('task_id', 'tool', 'model') if getattr(args, key)}
            payload = monitor_series_mod.build(args.state, granularity=args.granularity, scope=scope, start=args.start or None, end=args.end or None)
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(monitor_series_mod.render(payload), end='')
            return 0
        if args.monitor_action == 'forecast':
            spec = json.loads(Path(args.contract).read_text(encoding='utf-8'))
            payload = spend_forecast_mod.evaluate(args.state, spec)
            print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else spend_forecast_mod.render(payload))
            return 0
        if args.monitor_action == 'resolution':
            alert = alert_resolution_mod.load_alert(args.file, args.alert)
            registry = alert_resolution_mod.load_registry(args.registry) if args.registry else None
            print(json.dumps(alert_resolution_mod.from_alert(alert, registry=registry), ensure_ascii=False, indent=2))
            return 0
        if args.monitor_action == 'notify':
            payload = monitor_alerts_mod.emit(args.state, args.out, min_severity=args.severity)
            print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else monitor_alerts_mod.render(payload))
            return 0
        if args.monitor_action == 'pending':
            items = monitor_alerts_mod.pending(args.out)
            payload = {'schema': 'verovo.spend-alert-pending/1', 'pending_local_delivery': len(items), 'items': items, 'outbox': str(args.out)}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if args.monitor_action in ('track', 'freeze-baseline'):
            if not args.state:
                raise ValueError('%s needs --state STATE_JSON' % args.monitor_action)
            payload = monitor_state_mod.track_file(args.file, args.state, min_days=args.min_days, z_threshold=args.z, price_drift=args.price_drift, retry_threshold=args.retry_threshold, freeze=args.monitor_action == 'freeze-baseline')
            print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else monitor_mod.render(payload))
            return 0
        records = monitor_mod.load_records(args.file)
        base = monitor_mod.baseline(records, min_days=args.min_days)
        if args.monitor_action == 'ingest':
            print(json.dumps({'records': len(records), 'currencies': base['currencies'], 'single_currency': base['single_currency']}, indent=2))
            return 0
        if args.monitor_action == 'baseline':
            print(json.dumps(base, ensure_ascii=False, indent=2))
            return 0
        found = monitor_mod.anomalies(records, base, z_threshold=args.z, price_drift=args.price_drift, retry_threshold=args.retry_threshold)
        payload = monitor_mod.report(records, base, found)
        if args.monitor_action == 'anomalies':
            print(json.dumps(found, ensure_ascii=False, indent=2))
        elif args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(monitor_mod.render(payload))
        return 0
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_budget(args) -> int:
    try:
        if args.budget_action == 'apply':
            adapter = json.loads(Path(args.adapter).read_text(encoding='utf-8'))
            decision = json.loads(Path(args.decision).read_text(encoding='utf-8'))
            payload = control_adapter_mod.apply(adapter, decision, process_runner=run_process)
            if args.receipt_out:
                with Path(args.receipt_out).open('x', encoding='utf-8') as handle:
                    json.dump(payload['receipt'], handle, ensure_ascii=False, indent=2)
                    handle.write('\n')
            rendered = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
        elif args.budget_action == 'resume':
            document = json.loads(Path(args.budget).read_text(encoding='utf-8'))
            recovery = json.loads(Path(args.recovery).read_text(encoding='utf-8'))
            payload = budget_recovery_mod.evaluate(args.state, document, recovery, args.out)
            rendered = budget_recovery_mod.render(payload)
        elif args.budget_action == 'verify':
            decision = json.loads(Path(args.decision).read_text(encoding='utf-8'))
            receipt = json.loads(Path(args.receipt).read_text(encoding='utf-8'))
            payload = control_receipt_mod.evaluate(args.state, decision, receipt)
            rendered = control_receipt_mod.render(payload)
        else:
            document = json.loads(Path(args.budget).read_text(encoding='utf-8'))
            payload = budget_control_mod.evaluate(args.state, document)
            rendered = budget_control_mod.render(payload)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(rendered, end='')
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_control_coverage(args) -> int:
    try:
        return _emit_projection(control_coverage_mod.evaluate(control_coverage_mod.load_case(args.case)), control_coverage_mod.render, args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_spend_actions(args) -> int:
    try:
        output_error = _validate_output_paths([args.case], args.json, args.markdown)
        if output_error:
            raise ValueError(output_error)
        case_path = Path(args.case)
        case = json.loads(case_path.read_text(encoding='utf-8'))
        manifest_path = case_path.parent / 'manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else None
        result = spend_action_mod.build_action_list(case, case_path.parent, manifest)
        rendered_json = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
        rendered_markdown = spend_action_mod.action_markdown(result)
        if args.json:
            Path(args.json).write_text(rendered_json, encoding='utf-8')
        if args.markdown:
            Path(args.markdown).write_text(rendered_markdown, encoding='utf-8')
        print(rendered_json if args.json_only else rendered_markdown, end='')
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
