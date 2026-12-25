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

def cmd_sources(args) -> int:
    """Inventory every permitted local runtime, optionally analyzing each one."""
    try:
        (since, until) = _validate_run_args(args)
        inventory = discover_mod.inventory(since_days=None if args.all or since or until else args.days, explicit_dir=args.dir, scan_all=args.all, since=since, until=until)
        window_label = _window_label(args, since, until)
    except _InputError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    labels = {'codex': 'Codex', 'claude': 'Claude Code'}
    print('Local runtime inventory')
    for row in inventory['runtimes']:
        label = labels.get(row['runtime'], row['runtime'])
        if row['file_count']:
            print('- %s: %d file(s) | %s .. %s | %s' % (label, row['file_count'], row['earliest'] or 'unknown', row['latest'] or 'unknown', row['root']))
        else:
            print('- %s: no files | %s%s' % (label, row['root'], ' | ' + row['note'] if row.get('note') else ''))
    print('Boundary: %s' % inventory['boundary'])
    if not args.check:
        return 0
    selected = [row for row in inventory['runtimes'] if row['file_count'] and args.runtime in ('auto', row['runtime'])]
    if not selected:
        print('error: no discovered runtime matches --runtime %s' % args.runtime, file=sys.stderr)
        return 2
    command = 'python3 healthcheck/verovo ' + shlex.join(getattr(args, '_argv', sys.argv[1:]) or ['sources'])
    result = 0
    for row in selected:
        label = labels.get(row['runtime'], row['runtime'])
        html_path = '%s-%s.html' % (args.out_prefix, row['runtime'])
        json_path = '%s-%s.json' % (args.out_prefix, row['runtime'])
        print('\nAnalyzing %s (%d file(s))…' % (label, row['file_count']))
        code = _run_check(row['files'], 'own-data', window_label, command, html_path, json_path, None, None, not args.no_history, project=args.project, runtime=row['runtime'])
        result = result or code
    return result

def cmd_outcomes(args) -> int:
    """Verify outcome-unit JSONL against its schema and its own consistency."""
    schema_path = args.schema
    if not schema_path:
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        candidate = os.path.join(repo_root, 'schemas', 'outcome-unit.schema.json')
        if os.path.exists(candidate):
            schema_path = candidate
        else:
            print('error: no schema found next to this checkout; pass --schema /path/to/outcome-unit.schema.json', file=sys.stderr)
            return 2
    try:
        schema = outcomes_mod.load_schema(schema_path)
        units = outcomes_mod.load_units(args.units)
        result = outcomes_mod.verify_units(units, schema, contract_label=args.contract_label or '')
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(outcomes_mod.outcome_ledger_markdown(result))
    if args.json_out:
        try:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write outcome ledger: %s' % exc, file=sys.stderr)
            return 2
        print('\nOutcome ledger → %s' % os.path.abspath(args.json_out))
    return 0

def cmd_crm_join(args) -> int:
    """Join buyer CRM records to the export: fill empties, name conflicts."""
    try:
        rows = crm_mod.load_crm(args.crm)
        result = crm_mod.crm_join(args.export, rows, args.out)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(crm_mod.crm_join_report(result))
    print()
    print('Joined export → %s' % os.path.abspath(args.out))
    return 0

def cmd_telemetry_import(args) -> int:
    try:
        batch = telemetry_adapter_mod.load(Path(args.file), args.source, strict=False)
        payload = batch
        if args.mappings:
            mappings = json.loads(Path(args.mappings).read_text(encoding='utf-8'))
            payload = telemetry_identity_mod.associate(batch, mappings)
            payload['batch'] = batch
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print('遥测候选：%d 条｜来源：%s｜粒度：%s' % (batch['count'], batch['source_version'], ', '.join(batch.get('grains') or [])))
        print('原始记录：%d｜重复：%d｜无效：%d｜不支持：%d' % (batch['raw'], batch['duplicates'], batch['invalid'], batch['unsupported']))
        if args.mappings:
            print('身份关联：%s｜经济分区：%d｜未决项：%d' % (json.dumps(payload['counts'], sort_keys=True), len(payload['economics']), len(payload['open_items'])))
        print('这些记录尚未进入经济账本；成本归属、去重资格与对账仍需后续核验。')
    return 0
