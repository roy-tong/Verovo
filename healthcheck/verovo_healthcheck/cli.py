from dataclasses import MISSING as _LAZY_DEFAULT
"""CLI orchestration: check / demo / compare / selftest / history.

Exit codes (R5 contract):
  0  the check or compare ran and produced its output (findings or not)
  2  input/output error: no readable logs, bad arguments, unreadable directory,
     unusable snapshot, or report output cannot be written

A run with FINDING results still exits 0 — findings describe the user's agent
runs, not a failure of this tool.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from . import __version__
from . import checks as checks_mod
from . import claude as claude_adapter
from . import codex as codex_adapter
from . import discover as discover_mod
from . import history as history_mod
from . import report_html as html_mod
from . import report_text as text_mod
from . import share as share_mod
from . import snapshot as snapshot_mod
from . import schema as schema_mod
from . import sdk_events as sdk_events_mod
from . import settle as settle_mod
from . import vendors as vendors_mod
from . import dispute as dispute_mod
from . import export as export_mod
from . import prepare as prepare_mod
from . import recovery as recovery_mod
from . import crosscheck as crosscheck_mod
from . import ledger as ledger_mod
from . import rulesdiff as rulesdiff_mod
from . import narrative as narrative_mod
from . import delivery as delivery_mod
from . import dashboard as dashboard_mod
from . import outcomes as outcomes_mod
from . import crm as crm_mod
from . import periods as periods_mod
from . import certify as certify_mod
from . import incrementality as inc_mod
from . import monitor as monitor_mod
from . import monitor_state as monitor_state_mod
from . import monitor_alerts as monitor_alerts_mod
from . import monitor_series as monitor_series_mod
from . import alert_resolution as alert_resolution_mod
from . import spend_forecast as spend_forecast_mod
from . import budget_control as budget_control_mod
from . import budget_recovery as budget_recovery_mod
from . import control_adapter as control_adapter_mod
from . import control_receipt as control_receipt_mod
from . import experiment_export as experiment_export_mod
from . import experiment_runner as experiment_runner_mod
from verovo_local_runner import run_process
from . import tool_value as tool_value_mod
from . import tool_metrics as tool_metrics_mod
from . import evidence_review as evidence_review_mod
from . import control_coverage as control_coverage_mod
from . import experiment_pairs as experiment_pairs_mod
from . import decision_utility as decision_utility_mod
from . import templates as templates_mod
from . import commerce as commerce_mod
from . import pnl as pnl_mod
from . import audit as audit_mod
from . import taxonomy as tax_mod
from . import policy as policy_mod
from . import benchmark as bench_mod
from . import console as console_mod
from . import drilldown as drilldown_mod
from . import decisions as decisions_mod
from . import scaffold as scaffold_mod
from . import review as review_mod
from . import task_economics as economics_mod
from . import invoice_intake as invoice_mod
from . import period_intake as period_mod
from . import cost_drivers as drivers_mod
from . import optimization as optimization_mod
from . import optimization_review as optimization_review_mod
from . import optimization_loop as optimization_loop_mod
from . import human_baseline as human_baseline_mod
from . import proof_export as proof_mod
from . import next_cli as next_cli_mod
from . import spend_action as spend_action_mod
from . import provider_contract as provider_contract_mod
from . import telemetry_adapter as telemetry_adapter_mod
from . import telemetry_identity as telemetry_identity_mod
# Conformance pack loaded lazily in cmd_conformance

DEFAULT_DAYS = 7
DEFAULT_HTML = "verovo-report.html"


class _InputError(Exception):
    """User-facing input problem; message is printed and the run exits 2."""



_PART_MODULES = {0: 'verovo_healthcheck.cli_commands.audit_1', 1: 'verovo_healthcheck.cli_commands.audit_2', 2: 'verovo_healthcheck.cli_commands.core_1', 3: 'verovo_healthcheck.cli_commands.core_2', 4: 'verovo_healthcheck.cli_commands.core_3', 5: 'verovo_healthcheck.cli_commands.economics_1', 6: 'verovo_healthcheck.cli_commands.monitoring_1', 7: 'verovo_healthcheck.cli_commands.optimization_1', 8: 'verovo_healthcheck.cli_commands.parser_1', 9: 'verovo_healthcheck.cli_commands.parser_2', 10: 'verovo_healthcheck.cli_commands.parser_3', 11: 'verovo_healthcheck.cli_commands.telemetry_1'}
_PART_NAMES = {0: ['_run_check', '_check_dict', 'cmd_check', 'cmd_share', 'cmd_response_audit', '_selftest_snapshot_and_compare', 'cmd_selftest', '_selftest_share_flow', '_selftest_export_schemas', 'cmd_prepare', 'cmd_inspect_privacy'], 1: ['cmd_recovery', 'cmd_crosscheck', 'cmd_rules_diff', 'cmd_narrative', 'cmd_cm_ledger', 'cmd_demand_audit', 'cmd_benchmark_export', 'cmd_provider_check'], 2: ['_window_label', '_parse_date_arg', '_validate_output_paths', '_has_supported_signal', '_collect_paths', '_analyze', '_finding_dict', '_demo_fixture_path', '_fixture_path', '_resolve_snapshot_path', '_validate_run_args', 'cmd_demo', 'cmd_compare', 'cmd_validate', 'cmd_new_vector', 'cmd_inspect_input', 'cmd_conformance', 'cmd_history', 'cmd_trend', '_add_filter_args'], 3: ['cmd_recount', 'cmd_dispute', 'cmd_verify', 'cmd_delivery', 'cmd_dashboard', '_emit_projection', 'cmd_template', '_load_json', 'cmd_intent_taxonomy', 'cmd_console', 'cmd_drilldown', 'cmd_drivers', 'cmd_human_baseline', 'cmd_intake', 'cmd_proof', 'find_acceptance_home'], 4: ['main'], 5: ['cmd_settle', 'cmd_period_compare', 'cmd_tool_value', 'cmd_tool_value_export', 'cmd_commerce_ledger', 'cmd_pnl_trees', 'cmd_invoice_intake', 'cmd_economics'], 6: ['cmd_monitor', 'cmd_budget', 'cmd_control_coverage', 'cmd_spend_actions'], 7: ['cmd_certify', 'cmd_incrementality', 'cmd_evidence_review', 'cmd_review_queue', 'cmd_experiment_pairs', 'cmd_decision_utility', 'cmd_decision_audit', 'cmd_decisions', 'cmd_review', 'cmd_optimize', 'cmd_experiment', 'cmd_optimize_verify', 'cmd_optimize_loop'], 8: ['build_parser', '_parser_section_1'], 9: ['_parser_section_2'], 10: ['_parser_section_3'], 11: ['cmd_sources', 'cmd_outcomes', 'cmd_crm_join', 'cmd_telemetry_import']}
_PART_LOADED = set()
import types as _types
import importlib as _importlib

def _rebind_facade_function(value, g):
    if not isinstance(value, _types.FunctionType):
        return value
    bound = _types.FunctionType(value.__code__, g, value.__name__, value.__defaults__, value.__closure__)
    bound.__kwdefaults__ = value.__kwdefaults__
    bound.__annotations__ = dict(getattr(value, '__annotations__', {}))
    bound.__dict__.update(getattr(value, '__dict__', {}))
    return bound

def _load_part(_idx):
    if _idx not in _PART_LOADED:
        _mod = _importlib.import_module(_PART_MODULES[_idx])
        _g = globals()
        for _name in _PART_NAMES[_idx]:
            _value = getattr(_mod, _name, None)
            if _value is not None:
                _value = _rebind_facade_function(_value, _g)
                setattr(_mod, _name, _value)
                _g[_name] = _value
        _PART_LOADED.add(_idx)
    return _idx

def _lazy_export(_idx, _name):
    def _proxy(*args, **kwargs):
        _load_part(_idx)
        return globals()[_name](*args, **kwargs)
    _proxy.__name__ = _name
    _proxy.__qualname__ = _name
    return _proxy

_g = globals()
for _idx, _names in _PART_NAMES.items():
    for _name in _names:
        _g[_name] = _lazy_export(_idx, _name)
del _idx, _names, _name


if __name__ == "__main__":
    raise SystemExit(main())


