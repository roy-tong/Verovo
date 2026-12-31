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

def cmd_certify(args) -> int:
    """Grade a verification artifact on the VSS-1 adoption ladder."""
    try:
        doc = certify_mod.load_artifact(args.pack)
        result = certify_mod.certify(doc)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if args.emit_reproduction:
        print('Paste this into the artifact\'s "reproductions" array to promote it to stage-2:')
        print(certify_mod.emit_reproduction(doc, reproduced_by=args.emit_reproduction))
        return 0
    print(certify_mod.certification_report(result))
    if args.digest_out:
        try:
            with open(args.digest_out, 'w', encoding='utf-8') as fh:
                fh.write(result['digest'] + '\n')
        except OSError as exc:
            print('error: could not write digest: %s' % exc, file=sys.stderr)
            return 2
        print('Digest → %s' % os.path.abspath(args.digest_out))
    return 0

def cmd_incrementality(args) -> int:
    """Treatment-vs-holdout statistics. Evidence, never a verdict."""
    try:
        groups = inc_mod.load_groups(args.events, group_col=args.group_col, outcome_col=args.outcome_col)
        result = inc_mod.analyze(groups)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(inc_mod.report_text(result))
    if args.json_out:
        try:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write incrementality export: %s' % exc, file=sys.stderr)
            return 2
    return 0

def cmd_evidence_review(args) -> int:
    try:
        return _emit_projection(evidence_review_mod.evaluate(evidence_review_mod.load_case(args.case)), evidence_review_mod.render, args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_review_queue(args) -> int:
    try:
        requests = tool_metrics_mod.load_requests(args.file)
        return _emit_projection(tool_metrics_mod.analyze(requests, bootstrap=args.bootstrap, seed=args.seed), tool_metrics_mod.render, args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_experiment_pairs(args) -> int:
    try:
        return _emit_projection(experiment_pairs_mod.evaluate(experiment_pairs_mod.load_case(args.case), iterations=args.iterations, seed=args.seed), experiment_pairs_mod.render, args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_decision_utility(args) -> int:
    try:
        return _emit_projection(decision_utility_mod.evaluate(decision_utility_mod.load_case(args.case)), decision_utility_mod.render, args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_decision_audit(args) -> int:
    """Grade agent commercial executions against the decision policy."""
    try:
        policy = policy_mod.load_policy(args.policy)
        executions = policy_mod.load_executions(args.executions)
        result = policy_mod.audit_executions(policy, executions)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(policy_mod.audit_markdown(result))
    return 0

def cmd_decisions(args) -> int:
    """Record or review how verification changed business decisions."""
    if args.log_event:
        try:
            entry = decisions_mod.log_entry(args.log, engagement=args.engagement, vendor=args.vendor, decision_type=args.decision_type, linked=args.linked or '', outcome=args.outcome, amount=args.amount, note=args.note or '')
        except (ValueError, OSError) as exc:
            print('error: %s' % exc, file=sys.stderr)
            return 2
        print('recorded: %s %s %s (%s)' % (entry['date'], entry['engagement'], entry['vendor'], entry['decision_type']))
        return 0
    try:
        entries = decisions_mod.load_entries(args.log)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(decisions_mod.report_text(decisions_mod.report(entries)))
    return 0

def cmd_review(args) -> int:
    """Compare scoped buyer criteria with local evidence in two separate lanes."""
    if getattr(args, 'redacted', False):
        from verovo_healthcheck import privacy_redact as _pr
        return _pr.run_redacted_review(args)
    try:
        if args.init:
            if args.html or args.json:
                raise ValueError('--init creates a template; omit report output flags')
            with open(args.init, 'x', encoding='utf-8') as fh:
                json.dump(review_mod.template(), fh, ensure_ascii=False, indent=2)
                fh.write('\n')
            print('Created %s. Fill the scope, criteria and evidence paths before review.' % args.init)
            return 0
        task = os.path.join(os.path.dirname(review_mod.__file__), 'demo', 'buyer-review.json') if args.sample else args.task
        result = review_mod.evaluate(task, synthetic=args.sample)
        problem = _validate_output_paths(result['input_paths'], args.html, args.json)
        if problem:
            raise ValueError(problem)
        if args.html:
            with open(args.html, 'w', encoding='utf-8') as fh:
                fh.write(review_mod.report_html(result))
        if args.json:
            with open(args.json, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, ensure_ascii=False, indent=2, allow_nan=False)
                fh.write('\n')
        print(review_mod.report_text(result))
        return 0
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_optimize(args) -> int:
    """ROI-driven proposals with optional explicit scenario simulation."""
    try:
        case = economics_mod.load_case(args.case)
        scenarios = None
        if args.scenario:
            scenarios = json.loads(Path(args.scenario).read_text(encoding='utf-8'))
        payload = optimization_mod.propose(case, scenarios=scenarios)
        if args.json:
            with open(args.json, 'w', encoding='utf-8') as out:
                json.dump(payload, out, ensure_ascii=False, indent=2)
                out.write('\n')
        if args.markdown:
            with open(args.markdown, 'w', encoding='utf-8') as out:
                out.write(optimization_mod.markdown(payload))
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json_only else optimization_mod.markdown(payload))
        return 0 if payload.get('status') == 'ok' else 2
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_experiment(args) -> int:
    try:
        spec = json.loads(Path(args.contract).read_text(encoding='utf-8'))
        payload = experiment_runner_mod.run(spec, args.out, process_runner=run_process)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(experiment_runner_mod.render(payload), end='')
        return 0 if payload['status'] == 'PASS' else 1
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_optimize_verify(args) -> int:
    try:
        baseline = tool_value_mod.load_tasks(args.baseline)
        final = tool_value_mod.load_tasks(args.final)
        spec = json.loads(Path(args.contract).read_text(encoding='utf-8'))
        payload = optimization_review_mod.evaluate(baseline, final, spec)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(optimization_review_mod.render(payload), end='')
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_optimize_loop(args) -> int:
    try:
        if args.loop_action == 'create':
            spec = json.loads(Path(args.contract).read_text(encoding='utf-8'))
            payload = optimization_loop_mod.create(spec, args.out)
        elif args.loop_action == 'strategy':
            payload = optimization_loop_mod.strategy(args.dir, json.loads(args.planning), now=args.at)
        elif args.loop_action == 'tick':
            payload = optimization_loop_mod.tick(args.dir, now=args.at)
        elif args.loop_action == 'status':
            payload = optimization_loop_mod.status(args.dir, now=args.at)
        else:
            payload = optimization_loop_mod.set_paused(args.dir, args.loop_action == 'pause', now=args.at)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
