from __future__ import annotations
from collections import defaultdict
import os
from typing import Dict, List, Tuple
from verovo_healthcheck.model import CheckResult, Evidence, Finding, Overview, RetryChain, SessionRecord
from dataclasses import MISSING as _LAZY_DEFAULT

def _short(session_id: str) -> str:
    return session_id[:8] if session_id else '?'

def _session_key(s: SessionRecord) -> str:
    return s.session_id or s.path

def _exec_equivalent(a, b) -> bool:
    return (a.source, a.kind, a.exec_id, a.status, a.exit_code, a.cmd_hash, a.scope_hash, a.duration) == (b.source, b.kind, b.exec_id, b.status, b.exit_code, b.cmd_hash, b.scope_hash, b.duration)

def _canonical_execs(sessions: List[SessionRecord]):
    """Return one copy of each execution id across split/resumed files.

    The rollout format can write a session to more than one file. A repeated
    id with the same envelope is one execution; a repeated id with different
    outcomes is retained once as UNKNOWN so it cannot silently inflate or
    manufacture a success.
    """
    ordered = []
    seen = {}
    duplicates = []
    conflicts = []
    for s in sessions:
        skey = _session_key(s)
        for e in s.execs:
            key = (skey, e.exec_id) if e.exec_id else (skey, e.source, e.file, e.line)
            if key in seen:
                (owner, old) = seen[key]
                if _exec_equivalent(old, e):
                    duplicates.append((s, e))
                else:
                    old.status = 'unknown'
                    old.exit_code = None
                    conflicts.append((s, e))
                continue
            seen[key] = (s, e)
            ordered.append((s, e))
    return (ordered, duplicates, conflicts)

def _canonical_calls(sessions: List[SessionRecord]):
    ordered = []
    seen = set()
    for s in sessions:
        skey = _session_key(s)
        for c in s.calls:
            key = (skey, c.kind, c.call_id) if c.call_id else (skey, c.kind, c.file, c.line)
            if key in seen:
                continue
            seen.add(key)
            ordered.append((s, c))
    return ordered

def _latest_snapshot(group: List[SessionRecord]):
    if any((s.token_invalid for s in group)):
        return None
    thread = [snap for s in group for snap in s.thread_tokens]
    event = [snap for s in group for snap in s.tokens]
    candidates = thread or event
    if not candidates:
        return None
    return max(candidates, key=lambda x: (x.timestamp or '', x.line, x.file))

def build_overview(sessions: List[SessionRecord], window_label: str) -> Overview:
    ov = Overview(window_label=window_label, files=len(sessions))
    ov.sessions = len({s.session_id or s.path for s in sessions})
    for s in sessions:
        ov.lines += s.line_stats.total
        ov.corrupt_lines += s.line_stats.corrupt
        ov.truncated_files += 1 if s.truncated else 0
        ov.unknown_type_lines += sum(s.unknown_types.values())
        if s.started_at and (not ov.first_ts or s.started_at < ov.first_ts):
            ov.first_ts = s.started_at
        if s.last_ts and (not ov.last_ts or s.last_ts > ov.last_ts):
            ov.last_ts = s.last_ts
        for m in s.models:
            if m not in ov.models:
                ov.models.append(m)
        if s.cli_version and s.cli_version not in ov.cli_versions:
            ov.cli_versions.append(s.cli_version)
        ov.turns += s.turns
        ov.compactions += s.compactions
        ov.subagent_activity += s.subagent_activity
        ov.file_changes += s.file_changes
    (canonical, _duplicates, _conflicts) = _canonical_execs(sessions)
    for (_s, e) in canonical:
        ov.exec_total += 1
        if e.status == 'ok':
            ov.exec_ok += 1
        elif e.status == 'failed':
            ov.exec_failed += 1
        else:
            ov.exec_unknown += 1
    ov.call_total = len(_canonical_calls(sessions))
    exec_by_session = {_session_key(s) for (s, _e) in canonical}
    all_session_keys = {_session_key(s) for s in sessions}
    ov.sessions_without_exec_events = len(all_session_keys - exec_by_session)
    if ov.lines:
        ov.corrupt_ratio = ov.corrupt_lines / ov.lines
    groups: Dict[str, List[SessionRecord]] = defaultdict(list)
    for s in sessions:
        groups[_session_key(s)].append(s)
    token_sessions = 0
    for group in groups.values():
        if any((s.token_invalid for s in group)):
            ov.token_invalid_sessions += 1
        snap = _latest_snapshot(group)
        if snap is not None:
            token_sessions += 1
            ov.token_total_input += snap.input_tokens
            ov.token_cached_input += snap.cached_input
            ov.token_output += snap.output_tokens
            ov.token_reasoning_output += snap.reasoning_output
            ov.token_total_reported += snap.total_tokens
        elif not any((s.token_invalid for s in group)):
            ov.token_missing_sessions += 1
    ov.token_provable = bool(ov.sessions and token_sessions == ov.sessions)
    chains = all_retry_chains(sessions)
    ov.retry_chains = len(chains)
    ov.retry_attempts_in_chains = sum((c.attempts for c in chains))
    ov.unresolved_chains = sum((1 for c in chains if not c.resolved))
    ov.projects = _project_breakdown(sessions, canonical, chains)
    return ov

def _project_breakdown(sessions, canonical, chains):
    """Per-project aggregates on canonical (deduplicated) executions."""
    project_by_key: Dict[str, str] = {}
    for s in sessions:
        key = _session_key(s)
        if key not in project_by_key or (not project_by_key[key] and s.project):
            project_by_key[key] = s.project or '(unknown)'
    agg: Dict[str, Dict[str, int]] = {}
    for (key, project) in project_by_key.items():
        entry = agg.setdefault(project, {'sessions': 0, 'exec_total': 0, 'exec_failed': 0, 'retry_chains': 0})
        entry['sessions'] += 1
    for (_s, e) in canonical:
        project = project_by_key.get(_session_key(_s), '(unknown)')
        agg[project]['exec_total'] += 1
        if e.status == 'failed':
            agg[project]['exec_failed'] += 1
    for c in chains:
        project = project_by_key.get(c.session_id or c.file, '(unknown)')
        if project in agg:
            agg[project]['retry_chains'] += 1
    rows = [{'project': name, **counts} for (name, counts) in agg.items()]
    rows.sort(key=lambda r: (-r['exec_total'], r['project']))
    return rows[:8]

def session_summaries(sessions: List[SessionRecord]) -> List[Dict[str, object]]:
    """Canonical per-logical-session rows for snapshots (split files merged)."""
    (canonical, _duplicates, _conflicts) = _canonical_execs(sessions)
    groups: Dict[str, Dict[str, object]] = {}
    order: List[str] = []
    for s in sessions:
        key = _session_key(s)
        if key not in groups:
            groups[key] = {'session': s.session_id[:8] if s.session_id else '?', 'file': os.path.basename(s.path), 'project': s.project or '(unknown)', 'started_at': s.started_at, 'turns': 0, 'exec_total': 0, 'exec_failed': 0, 'retry_chains': 0}
            order.append(key)
        row = groups[key]
        row['turns'] += s.turns
        if not row['started_at'] and s.started_at:
            row['started_at'] = s.started_at
        if s.project and row['project'] == '(unknown)':
            row['project'] = s.project
    for (_s, e) in canonical:
        row = groups[_session_key(_s)]
        row['exec_total'] += 1
        if e.status == 'failed':
            row['exec_failed'] += 1
    for c in all_retry_chains(sessions):
        row = groups.get(c.session_id or c.file)
        if row is not None:
            row['retry_chains'] += 1
    return [groups[key] for key in order]

def retry_chains_for_session(s: SessionRecord) -> List[RetryChain]:
    """Maximal consecutive same-command blocks whose first attempt failed.

    A block of identical commands where the first execution failed and at
    least one more attempt followed is one retry chain = one logical
    operation executed N times.
    """
    chains: List[RetryChain] = []
    block: List = []
    blocks: List[List] = []

    def flush():
        if len(block) >= 2 and block[0].status == 'failed':
            blocks.append(list(block))
        block.clear()
    for e in s.execs:
        if e.status == 'unknown':
            flush()
            continue
        previous = block[-1] if block else None
        corrupt_gap = previous is not None and any((previous.line < line < e.line for line in s.corrupt_lines))
        file_boundary = previous is not None and previous.file != e.file
        same_scope = previous is not None and (previous.cmd_hash, previous.scope_hash, previous.kind, previous.source, previous.turn_index) == (e.cmd_hash, e.scope_hash, e.kind, e.source, e.turn_index)
        if not block or corrupt_gap or file_boundary or (not same_scope) or (previous.status == 'ok'):
            flush()
            block.append(e)
        else:
            block.append(e)
            if e.status == 'ok':
                flush()
    flush()
    for blk in blocks:
        chains.append(RetryChain(session_id=s.session_id, file=s.path, cmd_hash=blk[0].cmd_hash, kind=blk[0].kind, attempts=len(blk), outcomes=[e.status for e in blk], first_line=blk[0].line, last_line=blk[-1].line, resolved=blk[-1].status == 'ok'))
    return chains

def all_retry_chains(sessions: List[SessionRecord]) -> List[RetryChain]:
    (canonical, _duplicates, _conflicts) = _canonical_execs(sessions)
    grouped: Dict[str, SessionRecord] = {}
    execs_by_session: Dict[str, List] = defaultdict(list)
    for (s, e) in canonical:
        key = _session_key(s)
        if key not in grouped:
            grouped[key] = SessionRecord(path=s.path, session_id=s.session_id, corrupt_lines=list(s.corrupt_lines))
        elif s.corrupt_lines:
            grouped[key].corrupt_lines.extend(s.corrupt_lines)
        execs_by_session[key].append(e)
    out: List[RetryChain] = []
    for (key, execs) in execs_by_session.items():
        grouped[key].execs = execs
        out.extend(retry_chains_for_session(grouped[key]))
    return out
