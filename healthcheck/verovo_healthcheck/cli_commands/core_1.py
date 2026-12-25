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

def _window_label(args, since=None, until=None) -> str:
    if getattr(args, 'all', False):
        base = 'all local sessions'
    elif since or until:
        parts = []
        if since:
            parts.append(since.strftime('%Y-%m-%d'))
        parts.append('→')
        if until:
            parts.append(until.strftime('%Y-%m-%d'))
        base = 'sessions %s' % ' '.join(parts)
    elif getattr(args, 'dir', None):
        base = 'explicit directory: %s' % args.dir
    else:
        base = 'last %d day(s) of local sessions' % getattr(args, 'days', DEFAULT_DAYS)
    project = getattr(args, 'project', None)
    if project:
        base += ' · project ~%s' % project
    return base

def _parse_date_arg(text: Optional[str], flag: str):
    if not text:
        return None
    try:
        return discover_mod.parse_date(text)
    except ValueError as exc:
        raise _InputError('%s: %s' % (flag, exc))

def _validate_output_paths(input_paths: List[str], *output_paths) -> str:
    """Reject collisions and missing parents before any report is written."""
    outputs = [str(p) for p in output_paths if p]
    normalized = [os.path.realpath(os.path.abspath(p)) for p in outputs]
    if len(set(normalized)) != len(normalized):
        return 'HTML, JSON, snapshot, and share outputs must use different paths'
    inputs = {os.path.realpath(os.path.abspath(p)) for p in input_paths}
    if inputs.intersection(normalized):
        return 'an output path would overwrite an input log; choose another path'
    for (p, absolute) in zip(outputs, normalized):
        if os.path.exists(absolute):
            for source in input_paths:
                try:
                    if os.path.exists(source) and os.path.samefile(absolute, source):
                        return 'an output path refers to an input log (including a hard link); choose another path'
                except OSError:
                    continue
        if os.path.isdir(absolute):
            return 'output path is a directory: %s' % p
        parent = os.path.dirname(absolute)
        if not os.path.isdir(parent):
            return 'output parent directory does not exist: %s' % parent
    return ''

def _has_supported_signal(session) -> bool:
    return bool(session.session_id or session.execs or session.calls or session.tokens or session.thread_tokens or session.turns or session.compactions or session.file_changes or session.subagent_activity)

def _collect_paths(args, since=None, until=None) -> List[str]:
    """Shared input collection for check and compare-fresh runs."""
    if getattr(args, 'dir', None):
        if not os.path.isdir(args.dir):
            raise _InputError('--dir %s is not a directory' % args.dir)
        paths = sorted((os.path.join(base, name) for (base, _dirs, names) in os.walk(args.dir) for name in names if name.endswith('.jsonl')))
        if not paths:
            raise _InputError('no .jsonl files under %s' % args.dir)
        if since or until:
            (paths, skipped, undated) = discover_mod.filter_by_date(paths, since, until)
            if skipped:
                print('note: date filter skipped %d file(s)' % skipped)
            if undated:
                print('note: %d file(s) have no rollout date in the name and were kept (window cannot be decided)' % undated)
            if not paths:
                raise _InputError('the date filter removed every file under %s' % args.dir)
        runtime = getattr(args, 'runtime', 'auto')
        if runtime == 'auto':
            runtime = 'codex'
        return (paths, runtime)
    result = discover_mod.discover(since_days=None if getattr(args, 'all', False) or since or until else getattr(args, 'days', DEFAULT_DAYS), scan_all=getattr(args, 'all', False), since=since, until=until)
    for rt in result.runtimes:
        if rt.note:
            print('note [%s]: %s' % (rt.runtime, rt.note))
    wanted = getattr(args, 'runtime', 'auto')
    primary = None
    if wanted in ('codex', 'claude'):
        for rt in result.runtimes:
            if rt.runtime == wanted:
                primary = rt
                break
        if primary is None or not primary.files:
            raise _InputError('no %s log files found in the selected window. Try --days N, --since/--until, --all, or --dir <path>.' % ('Codex rollout' if wanted == 'codex' else 'Claude Code session'))
    else:
        for rt in result.runtimes:
            if rt.supported and rt.files:
                primary = rt
                break
        if primary is None:
            raise _InputError('no supported log files found in the selected window. Try --days N, --since/--until, --all, or --dir <path>.')
    return (primary.files, primary.runtime)

def _analyze(paths: List[str], project: Optional[str], window_label: str, runtime: str='codex', audit_mode: bool=False, sdk_events_path: Optional[str]=None):
    """Parse, filter, and run checks. Returns everything a report needs."""
    adapter = claude_adapter if runtime == 'claude' else codex_adapter
    sessions = [adapter.parse_session(p) for p in paths]
    if not any((_has_supported_signal(s) for s in sessions)):
        raise _InputError('no supported %s events found in the selected input' % ('Claude Code session' if runtime == 'claude' else 'Codex rollout'))
    if project:
        needle = project.lower()
        known = sorted({s.project or '(unknown)' for s in sessions})
        sessions = [s for s in sessions if needle in (s.project or '(unknown)').lower()]
        if not sessions:
            raise _InputError('no sessions match --project %r; known projects: %s' % (project, ', '.join(known) or 'none'))
    (ov, check_results, coverage, top3) = checks_mod.run_checks(sessions, window_label, audit_mode=audit_mode)
    rows = checks_mod.session_summaries(sessions)
    cross_side = None
    if sdk_events_path:
        try:
            sdk_events = sdk_events_mod.load_sdk_events(sdk_events_path)
            cross_side = sdk_events_mod.build_cross_side_report(sessions, sdk_events)
        except (ValueError, OSError) as exc:
            print('warning: --sdk-events could not be loaded: %s' % exc, file=sys.stderr)
    return (sessions, ov, check_results, coverage, top3, rows, cross_side)

def _finding_dict(f):
    return {'title': f.title, 'severity': f.severity, 'explanation': f.explanation, 'next_step': f.next_step, 'evidence': [{'session': e.session, 'file': e.file, 'line': e.line, 'detail': e.detail} for e in f.evidence]}

def _demo_fixture_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'demo', 'demo-codex.jsonl')

def _fixture_path(name: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', name)

def _resolve_snapshot_path(value) -> Optional[str]:
    if value is True:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        return 'verovo-snapshot-%s.json' % stamp
    return value

def _validate_run_args(args) -> Tuple[Optional[object], Optional[object]]:
    if getattr(args, 'days', DEFAULT_DAYS) < 0:
        raise _InputError('--days must be >= 0')
    since = _parse_date_arg(getattr(args, 'since', None), '--since')
    until = _parse_date_arg(getattr(args, 'until', None), '--until')
    if since and until and (until < since):
        raise _InputError('--until is earlier than --since')
    return (since, until)

def cmd_demo(args) -> int:
    fixture = _demo_fixture_path()
    if not os.path.isfile(fixture):
        print('error: demo fixture missing: %s' % fixture, file=sys.stderr)
        return 2
    command = 'python3 healthcheck/verovo ' + shlex.join(getattr(args, '_argv', sys.argv[1:]) or ['demo'])
    html_path = args.html or 'verovo-demo-report.html'
    snapshot_path = _resolve_snapshot_path(args.save_snapshot)
    return _run_check([fixture], 'synthetic-demo', 'synthetic demo session', command, html_path, args.json, args.share, snapshot_path, not args.no_history)

def cmd_compare(args) -> int:
    if len(args.snapshots) > 2:
        print('error: compare takes one snapshot (compared against a fresh run) or two snapshots', file=sys.stderr)
        return 2
    command = 'python3 healthcheck/verovo ' + shlex.join(getattr(args, '_argv', sys.argv[1:]) or ['compare'])
    try:
        snap_a = snapshot_mod.load_snapshot(args.snapshots[0])
        snap_a['_path'] = os.path.abspath(args.snapshots[0])
        if len(args.snapshots) == 2:
            snap_b = snapshot_mod.load_snapshot(args.snapshots[1])
            snap_b['_path'] = os.path.abspath(args.snapshots[1])
        else:
            (since, until) = _validate_run_args(args)
            (paths, runtime) = _collect_paths(args, since, until)
            window_label = _window_label(args, since, until)
            print('reading %d %s file(s) for the fresh side…' % (len(paths), 'Claude Code session' if runtime == 'claude' else 'rollout'))
            (_sessions, ov, check_results, _cov, _top, rows, _cs) = _analyze(paths, getattr(args, 'project', None), window_label, runtime)
            snap_b = snapshot_mod.build_snapshot(ov, check_results, rows, 'own-data', window_label, command)
            snap_b['_path'] = ''
    except (_InputError, snapshot_mod.SnapshotError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if args.json:
        output_error = _validate_output_paths([p for p in (snap_a.get('_path'), snap_b.get('_path')) if p], args.json)
        if output_error:
            print('error: %s' % output_error, file=sys.stderr)
            return 2
    cmp = snapshot_mod.compare_snapshots(snap_a, snap_b)
    print(snapshot_mod.render_compare_text(cmp))
    if args.json:
        try:
            with open(args.json, 'w', encoding='utf-8') as fh:
                json.dump(cmp, fh, ensure_ascii=True, indent=2)
        except OSError as exc:
            print('error: could not write compare export: %s' % exc, file=sys.stderr)
            return 2
        print('\nCompare export → %s' % os.path.abspath(args.json))
    if not args.no_history:
        history_mod.record_run({'ts': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'mode': 'compare', 'a': snap_a.get('_path') or 'in-memory', 'b': snap_b.get('_path') or 'fresh run', 'changed_verdicts': len(cmp['changed_verdicts'])})
    return 0

def cmd_validate(args) -> int:
    """Validate exported JSON files against their versioned schemas."""
    problems = 0
    for path in args.paths:
        (kind, errors) = schema_mod.validate_file(path)
        if errors:
            problems += 1
            print('%s: INVALID' % path)
            for err in errors:
                print('  - %s' % err)
        else:
            print('%s: valid %s' % (path, kind))
    print('validate: %s' % ('PASS' if problems == 0 else 'FAIL (%d invalid file(s))' % problems))
    return 0 if problems == 0 else 2

def cmd_new_vector(args) -> int:
    """Scaffold a CI-valid external conformance vector directory (C1)."""
    try:
        paths = scaffold_mod.scaffold(args.new_vector, out_root=args.out, contributed_by=args.by or '')
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print('Vector scaffold created:')
    for (key, path) in paths.items():
        print('  %-10s %s' % (key, path))
    print()
    print('Validate the generated fixture (should pass as-is):')
    print('  verovo conformance --fixture %s --metadata %s' % (paths['fixture'], paths['metadata']))
    return 0

def cmd_inspect_input(args) -> int:
    from verovo_healthcheck import input_inspect
    try:
        path_error = _validate_output_paths([args.path], args.json_out)
        if path_error:
            raise ValueError(path_error)
        result = input_inspect.inspect(args.path)
        if args.json_out:
            with open(args.json_out, 'w', encoding='utf-8') as fh:
                json.dump(result, fh, indent=2, ensure_ascii=False)
                fh.write('\n')
        print(input_inspect.render(result))
        return 0 if result['format'] in ('fmt002', 'canonical-observations', 'codex-rollout') else 2
    except (OSError, ValueError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2

def cmd_conformance(args) -> int:
    """Run the conformance pack on a caller-provided telemetry fixture.

    Delegates to the bundled Verovo Conformance Pack
    (PASS / FAIL / UNPROVABLE invariant checks).
    """
    if args.new_vector:
        args.out = args.out or os.path.join(os.getcwd(), 'conformance', 'vectors', 'external')
        return cmd_new_vector(args)
    if not args.fixture:
        print('error: provide --fixture <events.jsonl>. To try a synthetic sample, run:\n  verovo conformance --new-vector my-sample --out ./vectors\nthen run the validation command printed by the scaffold.', file=sys.stderr)
        return 2
    from verovo_healthcheck import input_inspect
    try:
        routing = input_inspect.inspect(args.fixture)
    except (OSError, ValueError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    if routing['format'] in ('canonical-observations', 'codex-rollout', 'mixed', 'ambiguous'):
        print(input_inspect.render(routing), file=sys.stderr)
        print('Conformance requires one FMT-002 input. No conformance verdict was produced.', file=sys.stderr)
        return 2
    try:
        from verovo_healthcheck import pack as pack_mod
    except ImportError as e:
        print('error: conformance pack not available in this install (%s). Run from the repository checkout for the full pack experience.' % e, file=sys.stderr)
        return 2
    argv = ['conformance', '--fixture', args.fixture]
    if args.metadata:
        argv += ['--metadata', args.metadata]
    if args.claims:
        argv += ['--claims', args.claims]
    if args.json_out:
        argv += ['--json', args.json_out]
    if args.require:
        argv += ['--require', args.require]
    return pack_mod.main(argv)

def cmd_history(args) -> int:
    if args.last < 1:
        print('error: --last must be >= 1', file=sys.stderr)
        return 2
    entries = history_mod.load_history()
    if not entries:
        print('no runs recorded yet (~/.verovo/history.jsonl)')
        return 0
    print('%d run(s) recorded locally (newest last):' % len(entries))
    for e in entries[-max(1, args.last):]:
        print('  %s  %-14s sessions=%s exec=%s failed=%s chains=%s' % (e.get('ts', '?'), e.get('mode', '?'), e.get('sessions', '?'), e.get('executions', '?'), e.get('failed', '?'), e.get('retry_chains', '?')))
    print('local file only — never uploaded; delete it to reset run numbering.')
    return 0

def cmd_trend(args) -> int:
    """Aggregate local run history into a trend report (weekly/monthly)."""
    t = history_mod.trend()
    print(history_mod.render_trend(t))
    return 0

def _add_filter_args(parser) -> None:
    parser.add_argument('--dir', help='explicit directory with agent session logs (skips auto-discovery; --runtime picks the adapter)')
    parser.add_argument('--runtime', choices=['auto', 'codex', 'claude'], default='auto', help="which runtime's logs to read (default auto: first supported runtime with files, Codex preferred)")
    parser.add_argument('--days', type=int, default=DEFAULT_DAYS, help='look back N days (default %d)' % DEFAULT_DAYS)
    parser.add_argument('--all', action='store_true', help='ignore the day window, scan every local session')
    parser.add_argument('--since', metavar='YYYY-MM-DD', default=None, help='only sessions on/after this date (overrides --days)')
    parser.add_argument('--until', metavar='YYYY-MM-DD', default=None, help='only sessions on/before this date (overrides --days)')
    parser.add_argument('--project', metavar='SUBSTRING', default=None, help='keep only sessions whose project (cwd basename) contains SUBSTRING, case-insensitive')
