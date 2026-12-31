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

def cmd_recount(args) -> int:
    """Tier 1: apply the vendor's own published rules to a counts-only export."""
    if args.list_vendors:
        for v in vendors_mod.list_vendors():
            price = '%s %s' % (v['currency'], v['unit_price']) if v.get('unit_price') else 'not published'
            print('%-12s %-34s [%s] %s' % (v['id'], v['name'], v['confidence'], price))
            print('             source: %s' % v['source'])
        return 0
    if getattr(args, 'sample', False):
        if args.export:
            print('error: --sample and --export are mutually exclusive', file=sys.stderr)
            return 2
        args.export = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'demo', 'sample-recount-export.csv')
        if not args.vendor:
            args.vendor = 'zendesk'
    if not args.export or not args.vendor:
        print('error: --export and --vendor are both required (or use --sample / --list-vendors)', file=sys.stderr)
        return 2
    try:
        export = vendors_mod.load_export(args.export)
    except OSError as exc:
        print('error: cannot read export: %s' % exc, file=sys.stderr)
        return 2
    if args.inspect:
        print('Column alignment — no numbers produced')
        print('=' * 50)
        print('export columns: %s' % ', '.join(export['export_columns']))
        print()
        print('matched:')
        for c in sorted(export['columns_found']):
            print('  %-36s -> %s' % (vendors_mod.COLUMN_ALIASES[c][0], c))
        if export['columns_missing']:
            print()
            print('MISSING (required):')
            for c in export['columns_missing']:
                print('  %s' % c)
            print()
            print('Every row will be cannot_settle. Fix the export before reading any recount.')
        else:
            print()
            print('all required columns matched. Re-run without --inspect to recount.')
        return 0
    try:
        result = vendors_mod.recount(export, args.vendor)
    except ValueError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    contract_lane = None
    if args.contract:
        try:
            contract = vendors_mod.load_contract(args.contract)
        except (ValueError, OSError) as exc:
            print('error: bad contract overlay: %s' % exc, file=sys.stderr)
            return 2
        contract_lane = vendors_mod.outcome_lane(export, args.vendor, contract)
    print(vendors_mod.recount_report(result))
    if contract_lane is not None:
        print()
        print(vendors_mod.outcome_lane_report(contract_lane))
    if args.json_out:
        if contract_lane is not None:
            result['contract_lane'] = contract_lane
        try:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write recount export: %s' % exc, file=sys.stderr)
            return 2
        print('\nRecount export → %s' % os.path.abspath(args.json_out))
    return 0

def cmd_dispute(args) -> int:
    """Build the negotiable Dispute & Recovery Pack."""
    try:
        pack = dispute_mod.build_pack(export_path=args.export, vendor_id=args.vendor, effects_path=args.effects, price=args.price, audit_cost=args.audit_cost, period_start=args.period_start, period_end=args.period_end, buyer_label=args.buyer, contract_path=args.contract)
    except ValueError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    except OSError as exc:
        print('error: cannot read input: %s' % exc, file=sys.stderr)
        return 2
    try:
        paths = dispute_mod.write_pack(pack, args.out)
    except OSError as exc:
        print('error: could not write pack: %s' % exc, file=sys.stderr)
        return 2
    claim = pack['claim']
    print('Dispute & Recovery Pack')
    print('=' * 50)
    print('vendor:            %s' % pack['vendor']['name'])
    print('billed, not billable under their own rule: %d' % claim['billed_but_not_billable'])
    print('billable, not billed (their favour):       %d' % claim['billable_but_not_billed'])
    print('net:               %+d' % claim['net'])
    print('cannot settle:     %d' % claim['cannot_settle'])
    if claim.get('dollars'):
        d = claim['dollars']
        print('net variance:      %s %s' % (pack['currency'], d['net_variance']))
    print()
    print('cover letter + appendix → %s' % os.path.abspath(paths['markdown']))
    print('machine-readable pack   → %s' % os.path.abspath(paths['json']))
    return 0

def cmd_verify(args) -> int:
    """Compose the Verified Ledger: every lane, one artifact."""
    try:
        doc = ledger_mod.build_ledger_document(export_path=args.export, vendor_id=args.vendor, contract_path=args.contract, effects_path=args.effects, ledger_path=args.ledger, confirmations_path=args.confirmations, price=args.price, audit_cost=args.audit_cost, period_start=args.period_start, period_end=args.period_end, buyer_label=args.buyer)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    try:
        paths = ledger_mod.write_ledger_document(doc, args.out)
    except OSError as exc:
        print('error: could not write verified ledger: %s' % exc, file=sys.stderr)
        return 2
    t1 = doc['tier1']
    t = t1['three_state_counts']
    print('Verified Ledger')
    print('=' * 50)
    print('vendor:         %s (registry v%s)' % (doc['vendor']['name'], doc['vendor']['rules_version']))
    print('three-state:    PASS %d / FAIL %d / UNPROVABLE %d' % (t['PASS'], t['FAIL'], t['UNPROVABLE']))
    for (label, key) in (('outcome lane', 'outcome_lane'), ('ledger crosscheck', 'billing_crosscheck'), ('recovery', 'recovery'), ('tier 2', 'tier2')):
        print('%-15s %s' % (label + ':', 'included' if doc.get(key) else '-'))
    print()
    print('ledger MD   → %s' % os.path.abspath(paths['markdown']))
    print('ledger JSON → %s' % os.path.abspath(paths['json']))
    print('next: verovo dashboard --pack %s --out dashboard.html' % paths['json'])
    return 0

def cmd_delivery(args) -> int:
    """Log delivery phases as they happen; report 附录 E metrics."""
    if args.log_event:
        try:
            event = delivery_mod.log_event(args.log, engagement=args.engagement, vendor=args.vendor, period_index=args.period_index, phase=args.phase, minutes=args.minutes, fingerprint=args.fingerprint or '', note=args.note or '')
        except (ValueError, OSError) as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
        print('logged: %s %s p%s %s %.1fmin' % (event['engagement'], event['vendor'], event['period_index'], event['phase'], event['minutes']))
        return 0
    try:
        events = delivery_mod.load_events(args.log)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(delivery_mod.report_text(delivery_mod.report(events)))
    return 0

def cmd_dashboard(args) -> int:
    """Render the offline single-file dashboard from a ledger or pack JSON."""
    try:
        doc = dashboard_mod.load_document(args.pack)
        html_text = dashboard_mod.render_dashboard(doc)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    try:
        with open(args.out, 'w', encoding='utf-8') as fh:
            fh.write(html_text + '\n')
    except OSError as exc:
        print('error: could not write dashboard: %s' % exc, file=sys.stderr)
        return 2
    print('Dashboard → %s' % os.path.abspath(args.out))
    return 0

def _emit_projection(payload, renderer, args) -> int:
    rendered = renderer(payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(rendered, end='')
    if args.markdown:
        Path(args.markdown).write_text(rendered, encoding='utf-8')
    return 0

def cmd_template(args) -> int:
    """Export/import/list engagement templates (method, never client data)."""
    if args.template_export:
        contract = None
        if args.contract:
            try:
                with open(args.contract, 'r', encoding='utf-8') as fh:
                    contract = json.load(fh)
            except (ValueError, OSError) as exc:
                print('error: cannot read contract: %s' % exc, file=sys.stderr)
                return 2
        cases = []
        if args.boundary:
            try:
                with open(args.boundary, 'r', encoding='utf-8') as fh:
                    cases = json.load(fh)
            except (ValueError, OSError) as exc:
                print('error: cannot read boundary cases: %s' % exc, file=sys.stderr)
                return 2
        doc = templates_mod.export_template(args.vendor, args.fingerprint or '', contract=contract, boundary_cases=cases, note=args.note or '')
        try:
            path = templates_mod.save_template(doc, args.dir)
        except (ValueError, OSError) as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
        print('Template → %s' % os.path.abspath(path))
        return 0
    templates = templates_mod.list_templates(args.dir)
    if not templates:
        print('no templates in %s' % args.dir)
        return 0
    print('Engagement templates (method artifacts — no client data)')
    print('=' * 58)
    for t in templates:
        print('%-40s %-10s fp=%s contract=%s cases=%d' % (t['file'], t['vendor'], t['fingerprint'][:12] or '-', 'yes' if t['contract'] else 'no', t['boundary_cases']))
    return 0

def _load_json(path: str):
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)

def cmd_intent_taxonomy(args) -> int:
    """Validate and health-check an intent-cluster taxonomy."""
    if args.seed:
        path = tax_mod.write_seed_template(args.file)
        print('Seed taxonomy with worked examples → %s' % os.path.abspath(path))
        return 0
    try:
        doc = tax_mod.load_taxonomy(args.file)
        stats = tax_mod.validate_taxonomy(doc)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(tax_mod.taxonomy_markdown(stats))
    return 0

def cmd_console(args) -> int:
    """Compose the user-facing console page from verification documents."""

    def _doc(path):
        return dashboard_mod.load_document(path) if path else None
    try:
        ledgers = [_doc(p) for p in args.ledger or []]
        page = console_mod.build_console_multi(meta={'title': args.title, 'vendor': args.vendor, 'period': args.period, 'buyer': args.buyer}, ledgers=[d for d in ledgers if d is not None], receipt=_doc(args.receipt), margin=_doc(args.margin), channel_audit=_doc(args.channel_audit), decisions=_doc(args.decisions))
        written = console_mod.write_console(page, args.out)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print('Console → %s' % os.path.abspath(written))
    print('open it in a browser - it is a single offline file.')
    return 0

def cmd_drilldown(args) -> int:
    """Replay ONE finding on screen: the row, the rule steps, the verdict."""
    try:
        export = vendors_mod.load_export(args.export)
        result = drilldown_mod.drilldown(export, args.vendor, conversation=args.conversation, line=args.line)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(drilldown_mod.drilldown_text(result, args.export))
    if args.md:
        try:
            with open(args.md, 'w', encoding='utf-8') as fh:
                fh.write(drilldown_mod.drilldown_markdown(result, args.export) + '\n')
        except OSError as exc:
            print('error: could not write drill-down: %s' % exc, file=sys.stderr)
            return 2
        print('\nDrill-down (markdown) → %s' % os.path.abspath(args.md))
    return 0

def cmd_drivers(args) -> int:
    """Break a case's cost into vendor/task/model/retry/allocation buckets."""
    try:
        payload = drivers_mod.analyze(economics_mod.load_case(args.case))
        if args.json:
            with open(args.json, 'w', encoding='utf-8') as out:
                json.dump(payload, out, ensure_ascii=False, indent=2)
                out.write('\n')
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json_only else drivers_mod.markdown(payload))
        return 0
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_human_baseline(args) -> int:
    try:
        spec = json.loads(Path(args.contract).read_text(encoding='utf-8'))
        payload = human_baseline_mod.evaluate(args.human, args.agent, spec)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(human_baseline_mod.render(payload), end='')
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_intake(args) -> int:
    """Assemble a task-economics case from a local billing-period bundle."""
    try:
        result = period_mod.intake(Path(args.bundle))
        report = result['report']
        outdir = Path(args.out)
        outdir.mkdir(parents=True, exist_ok=True)
        case_path = outdir / 'case.json'
        report_json = outdir / 'intake-report.json'
        report_md = outdir / 'intake-report.md'
        targets = [report_json, report_md] + ([case_path] if result['case_written'] else [])
        for target in targets:
            if target.exists() and (not args.force):
                raise ValueError('output exists: %s (pass --force to replace)' % target)
        if result['case_written']:
            case_path.write_text(json.dumps(result['case'], ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        report_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        report_md.write_text(period_mod.markdown(report), encoding='utf-8')
        print(json.dumps({'status': report['status'], 'case_written': result['case_written'], 'case': str(case_path) if result['case_written'] else None, 'report': str(report_json), 'markdown': str(report_md), 'counts': report['counts'], 'open_items': len(report['open_items'])}, ensure_ascii=False, indent=2))
        return 0 if report['status'] != 'blocked' else 3
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_proof(args) -> int:
    try:
        if args.proof_action in ('init-contract', 'lock', 'seal', 'verify-chain', 'tsa-stamp') or getattr(args, 'contract_lock', None):
            from verovo_healthcheck import proof_provenance as _prov
            return _prov.handle_proof_action(args)
        if args.proof_action == 'export':
            result = proof_mod.export_proof(args.bundle, args.out, by=args.by or '', classification=args.classification)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        result = proof_mod.replay_first_party_proof(args.proof_dir) if not args.bundle else proof_mod.replay_proof(args.proof_dir, args.bundle)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['status'] == 'PASS' else 1
    except (proof_mod.ProofExportError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({'status': 'error', 'reason': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

def find_acceptance_home():
    """找到 `ovo-lab` 运行时目录，找不到返回 None（优先 `OVO_ACCEPTANCE_HOME`）。

    从包目录逐级向上查找含 `ovo_acceptance/casebook.py` 的 `ovo-lab` 或 `ovo-acceptance`。
    """
    override = os.environ.get('OVO_ACCEPTANCE_HOME')
    if override:
        return Path(override)
    here = Path(__file__).resolve().parent
    for ancestor in [here] + list(here.parents):
        for name in ('ovo-lab', 'ovo-acceptance'):
            candidate = ancestor / name
            if (candidate / 'ovo_acceptance' / 'casebook.py').is_file():
                return candidate
    return None
