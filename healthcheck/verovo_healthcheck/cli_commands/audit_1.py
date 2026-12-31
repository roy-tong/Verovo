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

def _run_check(paths: List[str], mode: str, window_label: str, command: str, html_path: str, json_path, share_path, snapshot_path, use_history: bool, home=None, project=None, runtime: str='codex', audit_mode: bool=False, sdk_events_path: str=None, otel_path: Optional[str]=None, prom_path: Optional[str]=None) -> int:
    output_error = _validate_output_paths(paths, html_path, json_path, share_path, snapshot_path)
    if output_error:
        print('error: %s' % output_error, file=sys.stderr)
        return 2
    try:
        (sessions, ov, check_results, coverage, top3, rows, cross_side) = _analyze(paths, project, window_label, runtime, audit_mode=audit_mode, sdk_events_path=sdk_events_path)
    except _InputError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    summary = share_mod.build_share_summary(ov, check_results, mode, window_label, runtime=runtime)
    run_no = history_mod.run_number(mode, None) if use_history else 1
    runtime_note = 'runtime: %s adapter v%s' % (summary['runtime'], __version__)
    print(text_mod.render_terminal(ov, check_results, top3, mode, run_no, runtime_note))
    try:
        with open(html_path, 'w', encoding='utf-8') as fh:
            fh.write(html_mod.render_html(ov, check_results, coverage, top3, sessions, mode, window_label, command, summary))
        print('\nHTML report  → %s (contains local paths — do not upload as-is)' % os.path.abspath(html_path))
    except OSError as exc:
        print('\nerror: could not write HTML report: %s' % exc, file=sys.stderr)
        return 2
    payload = {'schema': schema_mod.REPORT_SCHEMA, 'tool': 'verovo-healthcheck', 'version': __version__, 'mode': mode, 'window': window_label, 'overview': snapshot_mod.overview_dict(ov), 'checks': [_check_dict(c) for c in check_results], 'coverage': [_finding_dict(f) for f in coverage], 'share_summary': summary}
    if json_path:
        try:
            with open(json_path, 'w', encoding='utf-8') as fh:
                json.dump(payload, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write JSON export: %s' % exc, file=sys.stderr)
            return 2
        print('JSON export  → %s' % os.path.abspath(json_path))
    if otel_path:
        try:
            with open(otel_path, 'w', encoding='utf-8') as fh:
                fh.write(export_mod.to_otel(payload))
        except OSError as exc:
            print('error: could not write OTel export: %s' % exc, file=sys.stderr)
        else:
            print('OTel export  → %s' % os.path.abspath(otel_path))
    if prom_path:
        try:
            with open(prom_path, 'w', encoding='utf-8') as fh:
                fh.write(export_mod.to_prometheus(payload))
        except OSError as exc:
            print('error: could not write Prometheus export: %s' % exc, file=sys.stderr)
        else:
            print('Prometheus  → %s' % os.path.abspath(prom_path))
    if share_path:
        if share_path.endswith('.json'):
            body = share_mod.share_json(summary)
        else:
            body = share_mod.share_markdown(summary)
        try:
            with open(share_path, 'w', encoding='utf-8') as fh:
                fh.write(body + '\n')
        except OSError as exc:
            print('error: could not write share summary: %s' % exc, file=sys.stderr)
            return 2
        print('Share summary → %s (sanitized: aggregate counts only)' % os.path.abspath(share_path))
    if snapshot_path:
        snap = snapshot_mod.build_snapshot(ov, check_results, rows, mode, window_label, command)
        try:
            snapshot_mod.save_snapshot(snap, snapshot_path)
        except OSError as exc:
            print('error: could not write snapshot: %s' % exc, file=sys.stderr)
            return 2
        print('Snapshot     → %s (local artifact; compare with `compare`)' % os.path.abspath(snapshot_path))
    if use_history:
        history_mod.record_run({'ts': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'mode': mode, 'window': window_label, 'sessions': ov.sessions, 'executions': ov.exec_total, 'failed': ov.exec_failed, 'retry_chains': ov.retry_chains, 'checks': {c.check_id: c.status for c in check_results}, 'report': os.path.abspath(html_path)}, home)
    return 0

def _check_dict(c):
    return {'check_id': c.check_id, 'name': c.name, 'status': c.status, 'summary': c.summary, 'unprovable_reason': c.unprovable_reason, 'findings': [_finding_dict(f) for f in c.findings]}

def cmd_inspect_privacy(args) -> int:
    from verovo_healthcheck import privacy_redact as _pr
    return _pr.cmd_inspect_privacy(args)


def cmd_check(args) -> int:
    if getattr(args, 'redacted', False):
        from verovo_healthcheck import privacy_redact as _pr
        return _pr.run_redacted_check(args)
    command = 'python3 healthcheck/verovo ' + shlex.join(getattr(args, '_argv', sys.argv[1:]) or ['check'])
    mode = 'own-data'
    try:
        (since, until) = _validate_run_args(args)
        (paths, runtime) = _collect_paths(args, since, until)
        window_label = _window_label(args, since, until)
    except _InputError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print('reading %d %s file(s)…' % (len(paths), 'Claude Code session' if runtime == 'claude' else 'rollout'))
    html_path = args.html or DEFAULT_HTML
    snapshot_path = _resolve_snapshot_path(args.save_snapshot)
    return _run_check(paths, mode, window_label, command, html_path, args.json, args.share, snapshot_path, not args.no_history, project=args.project, runtime=runtime, audit_mode=args.audit, sdk_events_path=args.sdk_events, otel_path=getattr(args, 'export_otel', None), prom_path=getattr(args, 'export_prometheus', None))

def cmd_share(args) -> int:
    """Preview-then-export: show the sanitized summary, write only with --out.

    The default is a PREVIEW on the terminal — nothing is exported until the
    user re-runs with an explicit --out after reviewing what would leave the
    machine. The summary is re-checked against the whitelist before either
    step (defense in depth for hand-edited or future report files).
    """
    (kind, errors) = schema_mod.validate_file(args.report)
    if errors:
        for err in errors:
            print('error: %s' % err, file=sys.stderr)
        return 2
    if kind != 'report':
        print('error: %s is a %s export; sharing works from a report export (`check --json` / `demo --json`)' % (args.report, kind), file=sys.stderr)
        return 2
    try:
        with open(args.report, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print('error: cannot re-read %s: %s' % (args.report, exc), file=sys.stderr)
        return 2
    summary = data.get('share_summary')
    problems = share_mod.summary_problems(summary)
    if problems:
        for problem in problems:
            print('error: refusing to show/export: %s' % problem, file=sys.stderr)
        return 2
    body = share_mod.share_json(summary) if (args.out or '').endswith('.json') else share_mod.share_markdown(summary)
    print('— sanitized share summary (preview) —')
    print(body)
    print('— end of preview · contains aggregate counts only; no prompts, paths, commands, repo names, or session ids —')
    if args.out:
        output_error = _validate_output_paths([args.report], args.out)
        if output_error:
            print('error: %s' % output_error, file=sys.stderr)
            return 2
        try:
            with open(args.out, 'w', encoding='utf-8') as fh:
                fh.write(body + '\n')
        except OSError as exc:
            print('error: could not write share summary: %s' % exc, file=sys.stderr)
            return 2
        print('\nExported → %s (saved locally; inspect the file before sharing)' % os.path.abspath(args.out))
    else:
        print('\nPreview only — nothing was written. To export after review, re-run with: --out summary.md')
    return 0

def cmd_response_audit(args) -> int:
    from verovo_healthcheck import response_audit
    try:
        error = _validate_output_paths(args.paths, args.json_out)
        if error:
            raise ValueError(error)
        result = response_audit.audit(args.paths)
        rendered = json.dumps(result, indent=2, ensure_ascii=True)
        if args.json_out:
            with open(args.json_out, 'w', encoding='utf-8') as stream:
                stream.write(rendered + '\n')
        print(rendered)
        return 0
    except (OSError, ValueError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def _selftest_snapshot_and_compare() -> int:
    ok = codex_adapter.parse_session(_fixture_path('codex-ok.jsonl'))
    retries = codex_adapter.parse_session(_fixture_path('codex-retries.jsonl'))
    (ov_a, checks_a, _cov, _top) = checks_mod.run_checks([ok], 'selftest-a')
    (ov_b, checks_b, _cov, _top) = checks_mod.run_checks([retries], 'selftest-b')
    rows_a = checks_mod.session_summaries([ok])
    rows_b = checks_mod.session_summaries([retries])
    snap_a = snapshot_mod.build_snapshot(ov_a, checks_a, rows_a, 'synthetic-demo', 'selftest-a', 'selftest')
    snap_b = snapshot_mod.build_snapshot(ov_b, checks_b, rows_b, 'synthetic-demo', 'selftest-b', 'selftest')
    problems = 0
    cmp = snapshot_mod.compare_snapshots(snap_a, snap_b)
    failed_row = next((r for r in cmp['rows'] if r['metric'] == 'failed executions'))
    if not failed_row['delta'].startswith('+'):
        print('  compare: failed-executions delta not positive  [MISMATCH]')
        problems += 1
    changed = {v['check_id'] for v in cmp['changed_verdicts']}
    if not {'HC-02', 'HC-03'}.issubset(changed):
        print('  compare: expected HC-02/HC-03 transitions missing  [MISMATCH]')
        problems += 1
    if cmp['token_state'] != 'provable' or not cmp['token_rows']:
        print('  compare: token sides should be provable here  [MISMATCH]')
        problems += 1
    unprov = dict(snap_b)
    unprov['overview'] = dict(snap_b['overview'], token=None, token_provable=False, token_missing_sessions=1)
    cmp2 = snapshot_mod.compare_snapshots(snap_a, unprov)
    if cmp2['token_state'] != 'unprovable' or cmp2['token_rows']:
        print('  compare: unprovable side must not produce deltas  [MISMATCH]')
        problems += 1
    if 'UNPROVABLE' not in snapshot_mod.render_compare_text(cmp2):
        print('  compare: unprovable token not rendered  [MISMATCH]')
        problems += 1
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'snap.json')
        snapshot_mod.save_snapshot(snap_a, path)
        loaded = snapshot_mod.load_snapshot(path)
        if loaded['overview']['exec_total'] != snap_a['overview']['exec_total']:
            print('  snapshot roundtrip lost counts  [MISMATCH]')
            problems += 1
        try:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump({'tool': 'other', 'schema': 1}, fh)
            snapshot_mod.load_snapshot(path)
            print('  snapshot: foreign file accepted  [MISMATCH]')
            problems += 1
        except snapshot_mod.SnapshotError:
            pass
    print('  snapshot + compare contracts  [%s]' % ('ok' if problems == 0 else 'see above'))
    return problems

def cmd_selftest(args) -> int:
    """Run the bundled fixtures through adapter + checks and verify verdicts."""
    cases = [('codex-ok.jsonl', 'HC-02', 'ok'), ('codex-retries.jsonl', 'HC-02', 'finding'), ('codex-retries.jsonl', 'HC-03', 'finding'), ('codex-duplicates.jsonl', 'HC-01', 'finding'), ('codex-corrupt.jsonl', 'HC-01', 'ok'), ('claude-ok.jsonl', 'HC-02', 'ok'), ('claude-retries.jsonl', 'HC-02', 'finding'), ('claude-retries.jsonl', 'HC-03', 'finding'), ('claude-duplicates.jsonl', 'HC-01', 'finding')]
    failures = 0
    for (name, check_id, expected) in cases:
        path = _fixture_path(name)
        adapter = claude_adapter if name.startswith('claude-') else codex_adapter
        session = adapter.parse_session(path)
        (ov, results, coverage, top3) = checks_mod.run_checks([session], 'selftest')
        verdict = next((c.status for c in results if c.check_id == check_id), None)
        status = 'ok' if verdict == expected else 'MISMATCH'
        if verdict != expected:
            failures += 1
        print('  %-28s %s expect=%s got=%s  [%s]' % (name, check_id, expected, verdict, status))
    empty = codex_adapter.parse_session(_fixture_path('codex-empty.jsonl'))
    if empty.line_stats.total != 0 or empty.execs or empty.calls:
        print('  %-28s [MISMATCH] empty file produced records' % 'codex-empty.jsonl')
        failures += 1
    else:
        print('  %-28s empty file → 0 records  [ok]' % 'codex-empty.jsonl')
    claude_empty = claude_adapter.parse_session(_fixture_path('claude-empty.jsonl'))
    if claude_empty.line_stats.total != 0 or claude_empty.execs or claude_empty.calls:
        print('  %-28s [MISMATCH] empty file produced records' % 'claude-empty.jsonl')
        failures += 1
    else:
        print('  %-28s empty file → 0 records  [ok]' % 'claude-empty.jsonl')
    summary_session = codex_adapter.parse_session(_fixture_path('codex-ok.jsonl'))
    (_ov, results, _cov, _top) = checks_mod.run_checks([summary_session], 'selftest')
    share = share_mod.build_share_summary(_ov, results, 'synthetic-demo', 'selftest')
    blob = share_mod.share_json(share) + share_mod.share_markdown(share)
    for planted in ('secret-project', 'Users/tongxiarui', 'call_demo_1', 'deploy-prod', 'SESSIONUUID'):
        if planted in blob:
            print('  share redaction [MISMATCH]: %s leaked' % planted)
            failures += 1
    print('  share redaction planted-string scan  [%s]' % ('ok' if failures == 0 else 'see above'))
    failures += _selftest_snapshot_and_compare()
    failures += _selftest_export_schemas()
    failures += _selftest_share_flow()
    print('selftest: %s' % ('PASS' if failures == 0 else 'FAIL (%d mismatches)' % failures))
    return 0 if failures == 0 else 1

def _selftest_share_flow() -> int:
    import tempfile
    problems = 0
    ok = codex_adapter.parse_session(_fixture_path('codex-ok.jsonl'))
    (ov, checks, _cov, _top) = checks_mod.run_checks([ok], 'selftest')
    summary = share_mod.build_share_summary(ov, checks, 'synthetic-demo', 'selftest')
    if share_mod.summary_problems(summary):
        print('  share flow: summary fails whitelist  [MISMATCH]')
        problems += 1
    preview = share_mod.share_markdown(summary)
    for planted in ('secret-project', 'Users/tongxiarui', 'call_demo_1', 'deploy-prod', 'SESSIONUUID'):
        if planted in preview:
            print('  share flow: %s leaked into preview  [MISMATCH]' % planted)
            problems += 1
    with tempfile.TemporaryDirectory() as tmp:
        report = os.path.join(tmp, 'run.json')
        snap = dict(schema=schema_mod.REPORT_SCHEMA, tool='verovo-healthcheck', version=__version__, mode='synthetic-demo', window='selftest', overview=snapshot_mod.overview_dict(ov), checks=[_check_dict(c) for c in checks], coverage=[], share_summary=summary)
        with open(report, 'w', encoding='utf-8') as fh:
            json.dump(snap, fh, ensure_ascii=True)
        with open(report, encoding='utf-8') as handle:
            body = share_mod.share_markdown(json.load(handle)['share_summary'])
        if 'Verovo Healthcheck' not in body:
            print('  share flow: report roundtrip preview broken  [MISMATCH]')
            problems += 1
    print('  share preview-then-export contracts  [%s]' % ('ok' if problems == 0 else 'see above'))
    return problems

def _selftest_export_schemas() -> int:
    import tempfile
    problems = 0
    ok = codex_adapter.parse_session(_fixture_path('codex-ok.jsonl'))
    (ov, checks, _cov, _top) = checks_mod.run_checks([ok], 'selftest')
    rows = checks_mod.session_summaries([ok])
    snap = snapshot_mod.build_snapshot(ov, checks, rows, 'synthetic-demo', 'selftest', 'selftest')
    errors = schema_mod.validate_snapshot(snap)
    if errors:
        print('  schema: snapshot has errors: %s' % errors[:3])
        problems += 1
    report = {'schema': schema_mod.REPORT_SCHEMA, 'tool': 'verovo-healthcheck', 'version': __version__, 'mode': 'synthetic-demo', 'window': 'selftest', 'overview': snapshot_mod.overview_dict(ov), 'checks': [_check_dict(c) for c in checks], 'coverage': [], 'share_summary': share_mod.build_share_summary(ov, checks, 'synthetic-demo', 'selftest')}
    errors = schema_mod.validate_report(report)
    if errors:
        print('  schema: report has errors: %s' % errors[:3])
        problems += 1
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'snap.json')
        snapshot_mod.save_snapshot(snap, path)
        (detected, errors) = schema_mod.validate_file(path)
        if detected != 'snapshot' or errors:
            print('  schema: file detection/validation failed  [MISMATCH]')
            problems += 1
        broken = dict(snap, schema=99)
        if not schema_mod.validate_snapshot(broken):
            print('  schema: broken schema version accepted  [MISMATCH]')
            problems += 1
    print('  export schema contracts  [%s]' % ('ok' if problems == 0 else 'see above'))
    return problems

def cmd_prepare(args) -> int:
    """Map a native vendor export onto the canonical columns. Judges nothing."""
    try:
        prepared = prepare_mod.prepare(args.export, args.vendor)
    except OSError as exc:
        print('error: cannot read export: %s' % exc, file=sys.stderr)
        return 2
    except ValueError as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(prepare_mod.prepare_report(prepared))
    if args.inspect:
        return 0
    try:
        written = prepare_mod.write_prepared(prepared, args.out)
    except OSError as exc:
        print('error: could not write prepared export: %s' % exc, file=sys.stderr)
        return 2
    print()
    print('Prepared canonical export → %s' % os.path.abspath(written))
    return 0
