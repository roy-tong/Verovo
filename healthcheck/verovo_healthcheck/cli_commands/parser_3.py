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

def _parser_section_3(p_com, provider_sub, sub):
    p_com.add_argument('--payments', required=True, help='merchant payment log CSV: payment_id,order_id,amount,type(charge|refund),created_at')
    p_com.add_argument('--policy-version', required=True, help='measurement policy version (governance: mixed versions are refused)')
    p_com.add_argument('--schema', default=None, help='commerce profile schema (default: repo copy)')
    p_com.add_argument('--json', dest='json_out', metavar='PATH', default=None)
    p_com.set_defaults(func=cmd_commerce_ledger)
    p_pnl = sub.add_parser('pnl-trees', help='Organic and Paid trees metered separately (F2.10): an order belongs to exactly one tree; ROAS is computed inside Paid only')
    p_pnl.add_argument('--orders', required=True, help='order CSV with channel(organic|paid)[,campaign_id]')
    p_pnl.add_argument('--campaigns', default=None, help='campaign ledger CSV: campaign_id,spend,conversations,engagements,conversions')
    p_pnl.set_defaults(func=cmd_pnl_trees)
    p_cml = sub.add_parser('cm-ledger', help='Contribution Margin ledger (F2.11): revenue - coupon - media spend - platform/payment cost - service fee - fulfillment variance - refund = CM')
    p_cml.add_argument('--orders', required=True)
    p_cml.add_argument('--costs', required=True, help='cost CSV: category(coupon|media_spend|platform_cost|payment_cost|service_fee|fulfillment_variance|refund),amount[,order_id]')
    p_cml.add_argument('--period', default=None)
    p_cml.set_defaults(func=cmd_cm_ledger)
    p_aud = sub.add_parser('demand-audit', help='channel potential vs operator performance (F2.12) -> Launch / Watch / Not ready')
    p_aud.add_argument('--measurements', required=True, help='metrics CSV: metric,value')
    p_aud.add_argument('--thresholds', required=True, help='thresholds JSON: {metric: {threshold}}')
    p_aud.add_argument('--channel', default=None)
    p_aud.set_defaults(func=cmd_demand_audit)
    p_tax = sub.add_parser('intent-taxonomy', help='validate an intent-cluster taxonomy (F2.13): Operating Cell = cluster x surface x proposition')
    p_tax.add_argument('--file', required=True, help='taxonomy JSON')
    p_tax.add_argument('--seed', action='store_true', help='write a starter taxonomy with worked examples')
    p_tax.set_defaults(func=cmd_intent_taxonomy)
    p_pol = sub.add_parser('decision-audit', help='grade agent commercial executions against the decision policy (F2.14): auto / approval / forbidden, every decision with its policy basis')
    p_pol.add_argument('--policy', required=True, help='policy JSON (schema verovo.commerce/decision-policy)')
    p_pol.add_argument('--executions', required=True, help='execution log JSONL: execution_id,action_type,value[,approver]')
    p_pol.set_defaults(func=cmd_decision_audit)
    p_ben = sub.add_parser('benchmark-export', help='export the anonymous cross-brand benchmark (F2.15): min-brands suppression, identifier columns refused, customer data never enters the shared pool')
    p_ben.add_argument('--rows', required=True, help='brand metric rows CSV: brand_key,bucket,value')
    p_ben.add_argument('--min-brands', type=int, default=bench_mod.DEFAULT_MIN_BRANDS, help='minimum distinct brands per published bucket')
    p_ben.add_argument('--taxonomy-version', default=None)
    p_ben.add_argument('--method-ref', default=None)
    p_ben.add_argument('--out', metavar='PATH', default=None)
    p_ben.set_defaults(func=cmd_benchmark_export)
    p_con = sub.add_parser('console', help='compose the user-facing console page (one integrated, plain-language page) from verification documents')
    p_con.add_argument('--ledger', metavar='JSON', action='append', default=None, help='verified-ledger.json (drives the billing flow); repeat once per vendor for a multi-vendor console (pool §七 B1)')
    p_con.add_argument('--receipt', metavar='JSON', default=None, help='commerce measurement receipt')
    p_con.add_argument('--margin', metavar='JSON', default=None, help='contribution margin report')
    p_con.add_argument('--channel-audit', metavar='JSON', default=None, dest='channel_audit', help='channel demand audit')
    p_con.add_argument('--decisions', metavar='JSON', default=None, help='commercial decision audit')
    p_con.add_argument('--title', default='Bill verification')
    p_con.add_argument('--vendor', default=None)
    p_con.add_argument('--period', default=None)
    p_con.add_argument('--buyer', default=None)
    p_con.add_argument('--out', metavar='PATH', required=True, help='console HTML path')
    p_con.set_defaults(func=cmd_console)
    p_drill = sub.add_parser('drilldown', help="replay ONE finding on screen: the exported row, every rule step that fired, the verdict, and the command to re-run it (the 're-check one judgement' promise)")
    p_drill.add_argument('--export', metavar='PATH', required=True, help='canonical counts-only CSV export')
    p_drill.add_argument('--vendor', required=True)
    p_drill.add_argument('--conversation', default=None, help='the conversation id to replay')
    p_drill.add_argument('--line', type=int, default=None, help='alternatively, the export line number')
    p_drill.add_argument('--md', metavar='PATH', default=None, help='also write a markdown replay here')
    p_drill.set_defaults(func=cmd_drilldown)
    p_dec = sub.add_parser('decisions', help='record or review how the buyer used the verification in a business decision (third value book, kept separate from cash and hours)')
    p_dec.add_argument('--log', metavar='JSONL', required=True, help='local decision journal (append-only)')
    p_dec.add_argument('--log-event', action='store_true', dest='log_event', help='append one decision record')
    p_dec.add_argument('--engagement', default=None)
    p_dec.add_argument('--vendor', default=None)
    p_dec.add_argument('--type', default=None, dest='decision_type', choices=list(decisions_mod.DECISION_TYPES))
    p_dec.add_argument('--linked', default=None, help='finding it rests on (conversation id), or omit for the review as a whole')
    p_dec.add_argument('--outcome', default='pending', choices=list(decisions_mod.OUTCOMES))
    p_dec.add_argument('--amount', type=float, default=None, help='context amount (never summed with recovery)')
    p_dec.add_argument('--note', default=None)
    p_dec.set_defaults(func=cmd_decisions)
    p_hist = sub.add_parser('history', help='show local run history')
    p_hist.add_argument('--last', type=int, default=10)
    p_hist.set_defaults(func=cmd_history)
    p_trend = sub.add_parser('trend', help='aggregate run history into weekly/monthly trend report')
    p_trend.set_defaults(func=cmd_trend)
    p_self = sub.add_parser('selftest', help='verify adapters/checks on bundled fixtures')
    p_self.set_defaults(func=cmd_selftest)
    next_cli_mod.register(sub, provider_sub)
