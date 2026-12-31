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

def _parser_section_2(action, p_recovery, sub):
    p_recovery.set_defaults(func=cmd_recovery)
    p_xcheck = sub.add_parser('crosscheck', help='put your export and your billing ledger side by side; disagreements are named, never resolved')
    p_xcheck.add_argument('--export', metavar='PATH', required=True, help='canonical counts-only CSV export')
    p_xcheck.add_argument('--ledger', metavar='PATH', required=True, help='buyer billing ledger CSV (conversation_id,amount,billed_at)')
    p_xcheck.add_argument('--vendor', required=True, help="which vendor's registry entry applies")
    p_xcheck.add_argument('--json', dest='json_out', metavar='PATH', default=None)
    p_xcheck.set_defaults(func=cmd_crosscheck)
    p_verify = sub.add_parser('verify', help='compose the Verified Ledger: Tier 1 + outcome lane + ledger cross-check + recovery, one artifact')
    p_verify.add_argument('--export', metavar='PATH', required=True)
    p_verify.add_argument('--vendor', required=True)
    p_verify.add_argument('--contract', metavar='JSON', default=None, help='buyer outcome-standard overlay')
    p_verify.add_argument('--effects', metavar='PATH', default=None, help='effect-confirmed JSONL for the Tier 2 lane')
    p_verify.add_argument('--ledger', metavar='PATH', default=None, help='buyer billing ledger CSV (计费流水)')
    p_verify.add_argument('--confirmations', metavar='CSV', default=None, help='vendor concessions CSV for the recovery lane')
    p_verify.add_argument('--price', type=float, default=None)
    p_verify.add_argument('--audit-cost', type=float, default=None, dest='audit_cost')
    p_verify.add_argument('--period-start', default=None)
    p_verify.add_argument('--period-end', default=None)
    p_verify.add_argument('--buyer', default=None)
    p_verify.add_argument('--out', metavar='DIR', default='verified-ledger', help='output directory (default ./verified-ledger)')
    p_verify.set_defaults(func=cmd_verify)
    p_rdiff = sub.add_parser('rules-diff', help='diff two vendor-rules snapshots; exit 1 on a material change (the monthly subscription ritual)')
    p_rdiff.add_argument('old', metavar='OLD.json', help="last period's registry snapshot")
    p_rdiff.add_argument('--rules', metavar='NEW.json', default=None, help='the new registry (default: the packaged one)')
    p_rdiff.add_argument('--json', dest='json_out', metavar='PATH', default=None)
    p_rdiff.set_defaults(func=cmd_rules_diff)
    p_narr = sub.add_parser('narrative', help='two-step letter drafting: --emit-prompt writes the prompt built from the pack; run your own model on it; --check-draft verifies every number against the pack and refuses a violating draft (the rule-based template ships instead)')
    p_narr.add_argument('--pack', metavar='JSON', required=True, help='a `dispute` pack (dispute-pack.json)')
    p_narr.add_argument('--audience', choices=['vendor', 'finance'], default='vendor', help='vendor letter or internal finance note')
    p_narr.add_argument('--emit-prompt', metavar='PATH', default=None, dest='emit_prompt', help='step 1: write the drafting prompt here')
    p_narr.add_argument('--check-draft', metavar='PATH', default=None, dest='check_draft', help="step 2: the model's draft to verify and ship (or fall back from)")
    p_narr.add_argument('--out', metavar='PATH', default=None, help='write the narrative here (default: stdout)')
    p_narr.set_defaults(func=cmd_narrative)
    p_deli = sub.add_parser('delivery', help='log first-look phases as they happen and report the appendix-E metrics: first look ≤10h, third period ≤1h, reuse ≥70%%')
    p_deli.add_argument('--log', metavar='JSONL', required=True, help='local delivery journal (append-only)')
    p_deli.add_argument('--log-event', action='store_true', help='append one phase event (requires the options below)')
    p_deli.add_argument('--engagement', default=None, help='engagement label')
    p_deli.add_argument('--vendor', default=None)
    p_deli.add_argument('--period-index', type=int, default=None, help='billing period: 1 = first look')
    p_deli.add_argument('--phase', default=None, help='one of: %s' % ', '.join(delivery_mod.PHASES))
    p_deli.add_argument('--minutes', type=float, default=None)
    p_deli.add_argument('--fingerprint', default=None, help='mapping fingerprint from `prepare` (reuse tracking)')
    p_deli.add_argument('--note', default=None)
    p_deli.set_defaults(func=cmd_delivery)
    p_dash = sub.add_parser('dashboard', help='render the offline single-file HTML dashboard from a verified-ledger.json or dispute-pack.json')
    p_dash.add_argument('--pack', metavar='JSON', required=True, dest='pack', help='verified-ledger.json or dispute-pack.json')
    p_dash.add_argument('--out', metavar='PATH', required=True, help='dashboard HTML path')
    p_dash.set_defaults(func=cmd_dashboard)
    p_out = sub.add_parser('outcomes', help='verify outcome-unit JSONL (schema + internal consistency, fail-closed): counted/unproven/disputed/retracted/invalid')
    p_out.add_argument('--units', required=True, help='outcome-unit JSONL')
    p_out.add_argument('--schema', default=None, help='outcome-unit schema (default: repo copy)')
    p_out.add_argument('--contract-label', default=None, dest='contract_label')
    p_out.add_argument('--json', dest='json_out', metavar='PATH', default=None)
    p_out.set_defaults(func=cmd_outcomes)
    p_crm = sub.add_parser('crm-join', help='join buyer CRM/business records to the export: fills EMPTY judgement cells (provenance says so), conflicts are named, never resolved')
    p_crm.add_argument('--export', required=True, help='canonical export CSV')
    p_crm.add_argument('--crm', required=True, help='CRM CSV: conversation_id[,reopened_at,human_handover_at]')
    p_crm.add_argument('--out', required=True, help='joined export path')
    p_crm.set_defaults(func=cmd_crm_join)
    p_per = sub.add_parser('period-compare', help='two verified ledgers in, one honest delta out (three-state, variance, new/cleared disputes, recovery)')
    p_per.add_argument('previous', metavar='PREV.json')
    p_per.add_argument('current', metavar='CURR.json')
    p_per.add_argument('--out', metavar='PATH', default=None, help='write the compare report here')
    p_per.set_defaults(func=cmd_period_compare)
    p_cert = sub.add_parser('certify', help='grade a verified ledger / dispute pack on the VSS-1 adoption ladder (stage-0 self-attested .. stage-3 counterparty accepted) + deterministic digest')
    p_cert.add_argument('--pack', required=True, metavar='JSON')
    p_cert.add_argument('--digest-out', metavar='PATH', default=None, dest='digest_out', help='write the deterministic digest here (for your own signing tool)')
    p_cert.add_argument('--emit-reproduction', metavar='WHO', default=None, dest='emit_reproduction', help='print the reproductions block to paste into the artifact for a Stage-2 promotion (argument = who re-ran it)')
    p_cert.set_defaults(func=cmd_certify)
    p_inc = sub.add_parser('incrementality', help='treatment-vs-holdout statistics (two-proportion z + Newcombe CI). Evidence about a difference — never a billing verdict')
    p_inc.add_argument('--events', required=True, help='CSV: group(treatment|holdout),converted(0/1)')
    p_inc.add_argument('--group-col', default='group', dest='group_col')
    p_inc.add_argument('--outcome-col', default='converted', dest='outcome_col')
    p_inc.add_argument('--json', dest='json_out', metavar='PATH', default=None)
    p_inc.set_defaults(func=cmd_incrementality)
    p_telemetry = sub.add_parser('telemetry-import', help='read OTel, LiteLLM, ccusage, OpenAI, Anthropic, Langfuse, Bedrock or OVO events as candidate observations; no ledger promotion')
    p_telemetry.add_argument('--file', required=True, help='OTel, LiteLLM, ccusage, OpenAI usage/cost, Anthropic usage/cost, Langfuse, Bedrock or OVO telemetry export (JSON/JSONL/CSV)')
    p_telemetry.add_argument('--source', required=True, choices=tuple(telemetry_adapter_mod.PARSERS))
    p_telemetry.add_argument('--mappings', help='explicit Request/Span/Attempt/Operation/Task mapping JSON')
    p_telemetry.add_argument('--json', action='store_true')
    p_telemetry.set_defaults(func=cmd_telemetry_import)
    p_mon = sub.add_parser('monitor', help='continuous spend observation: ingest usage, build a local baseline, surface anomalies')
    msub = p_mon.add_subparsers(dest='monitor_action', required=True)
    for action in ('ingest', 'baseline', 'anomalies', 'report', 'track', 'freeze-baseline'):
        item = msub.add_parser(action)
        item.add_argument('--file', required=True, help='usage CSV or JSONL')
        item.add_argument('--state', default='', help='persistent state for track/freeze-baseline')
        item.add_argument('--min-days', type=int, default=7, dest='min_days')
        item.add_argument('--z', type=float, default=3.5)
        item.add_argument('--price-drift', type=float, default=0.2, dest='price_drift')
        item.add_argument('--retry-threshold', type=int, default=5, dest='retry_threshold')
        item.add_argument('--json', action='store_true')
        item.set_defaults(func=cmd_monitor)
    p_mon_notify = msub.add_parser('notify', help='append deduplicated active anomalies to a local JSONL outbox; no external delivery')
    p_mon_notify.add_argument('--state', required=True, help='persistent monitor state JSON')
    p_mon_notify.add_argument('--out', required=True, help='local alert outbox JSONL')
    p_mon_notify.add_argument('--severity', choices=('low', 'medium', 'high'), default='low')
    p_mon_notify.add_argument('--json', action='store_true')
    p_mon_notify.set_defaults(func=cmd_monitor)
    p_mon_pending = msub.add_parser('pending', help='list local alerts without a confirmed delivery receipt')
    p_mon_pending.add_argument('--out', required=True, help='local alert outbox JSONL')
    p_mon_pending.add_argument('--json', action='store_true')
    p_mon_pending.set_defaults(func=cmd_monitor)
    p_mon_resolution = msub.add_parser('resolution', help='project one local alert into ovo.problem-resolution/1; read-only')
    p_mon_resolution.add_argument('--file', required=True, help='alert JSON or outbox JSONL')
    p_mon_resolution.add_argument('--alert', required=True, help='alert_id')
    p_mon_resolution.add_argument('--registry', default='', help='authorized local task-mapping or approved-billing-rule registry JSON')
    p_mon_resolution.add_argument('--json', action='store_true')
    p_mon_resolution.set_defaults(func=cmd_monitor)
    p_mon_forecast = msub.add_parser('forecast', help='estimate remaining task cost from local observed cost and explicit progress')
    p_mon_forecast.add_argument('--state', required=True, help='persistent monitor state JSON')
    p_mon_forecast.add_argument('--contract', required=True, help='verovo.spend-forecast/1 JSON')
    p_mon_forecast.add_argument('--json', action='store_true')
    p_mon_forecast.set_defaults(func=cmd_monitor)
    p_mon_series = msub.add_parser('series', help='group observed spend into UTC minute/hour/day buckets by currency')
    p_mon_series.add_argument('--state', required=True, help='persistent monitor state JSON')
    p_mon_series.add_argument('--granularity', choices=('minute', 'hour', 'day'), default='day')
    p_mon_series.add_argument('--start', default='', help='optional inclusive ISO timestamp')
    p_mon_series.add_argument('--end', default='', help='optional exclusive ISO timestamp')
    p_mon_series.add_argument('--task-id', default='')
    p_mon_series.add_argument('--tool', default='')
    p_mon_series.add_argument('--model', default='')
    p_mon_series.add_argument('--json', action='store_true')
    p_mon_series.set_defaults(func=cmd_monitor)
    p_budget = sub.add_parser('budget', help='evaluate local observed spend against an explicit budget contract')
    budget_sub = p_budget.add_subparsers(dest='budget_action', required=True)
    p_budget_check = budget_sub.add_parser('check', help='emit advisory allow/warn/hold/review; never applies external control')
    p_budget_check.add_argument('--state', required=True, help='persistent monitor state JSON')
    p_budget_check.add_argument('--budget', required=True, help='verovo.spend-budget/1 JSON')
    p_budget_check.add_argument('--json', action='store_true')
    p_budget_check.set_defaults(func=cmd_budget)
    p_budget_apply = budget_sub.add_parser('apply', help='execute an explicitly authorized hold adapter and read back runtime state')
    p_budget_apply.add_argument('--adapter', required=True, help='verovo.spend-control-adapter/1 JSON')
    p_budget_apply.add_argument('--decision', required=True, help='current hold decision JSON')
    p_budget_apply.add_argument('--receipt-out', default='', help='new receipt JSON; never overwritten')
    p_budget_apply.add_argument('--json', action='store_true')
    p_budget_apply.set_defaults(func=cmd_budget)
    p_budget_verify = budget_sub.add_parser('verify', help='reconcile a local runtime stop readback with subsequent observed spend')
    p_budget_verify.add_argument('--state', required=True, help='persistent monitor state JSON')
    p_budget_verify.add_argument('--decision', required=True, help='spend-control-decision JSON')
    p_budget_verify.add_argument('--receipt', required=True, help='verovo.spend-control-receipt/1 JSON')
    p_budget_verify.add_argument('--json', action='store_true')
    p_budget_verify.set_defaults(func=cmd_budget)
    p_budget_resume = budget_sub.add_parser('resume', help='record named budget recovery only after current-budget and running-readback checks')
    p_budget_resume.add_argument('--state', required=True, help='persistent monitor state JSON')
    p_budget_resume.add_argument('--budget', required=True, help='current verovo.spend-budget/1 JSON')
    p_budget_resume.add_argument('--recovery', required=True, help='verovo.spend-budget-recovery/1 JSON')
    p_budget_resume.add_argument('--out', required=True, help='append-only local recovery history JSONL')
    p_budget_resume.add_argument('--json', action='store_true')
    p_budget_resume.set_defaults(func=cmd_budget)
    p_tv = sub.add_parser('tool-value', help='compare comparable task groups on success rate and cost per success; no call-share attribution')
    p_tv.add_argument('--file', help='declared task CSV or JSONL (compatibility input)')
    p_tv.add_argument('--economics-case', help='canonical task-economics case JSON; costs and acceptance are derived')
    p_tv.add_argument('--group-col', default='group', dest='group_col')
    p_tv.add_argument('--success-col', default='success', dest='success_col')
    p_tv.add_argument('--cost-col', default='cost', dest='cost_col')
    p_tv.add_argument('--retry-col', default='retry_cost', dest='retry_col')
    p_tv.add_argument('--value-per-success', default=None, dest='value_per_success')
    p_tv.add_argument('--json', action='store_true')
    p_tv.set_defaults(func=cmd_tool_value)
    p_tv_export = sub.add_parser('tool-value-export', help='export comparable tasks and explicit preregistration as a shared experiment contract')
    p_tv_export.add_argument('--file', required=True, help='task CSV or JSONL')
    p_tv_export.add_argument('--design', required=True, help='explicit experiment design JSON')
    p_tv_export.add_argument('--out', required=True, help='new output JSON; never overwritten')
    p_tv_export.add_argument('--group-col', default='group', dest='group_col')
    p_tv_export.add_argument('--success-col', default='success', dest='success_col')
    p_tv_export.add_argument('--cost-col', default='cost', dest='cost_col')
    p_tv_export.add_argument('--retry-col', default='retry_cost', dest='retry_col')
    p_tv_export.set_defaults(func=cmd_tool_value_export)
    p_ev = sub.add_parser('evidence-review', help='evidence-tiered payable range and evidence requests; unresolved attempts stay unresolved')
    p_ev.add_argument('--case', required=True, help='verovo.evidence-review/1 JSON')
    p_ev.add_argument('--json', action='store_true')
    p_ev.add_argument('--markdown', default=None, help='write the evidence review here')
    p_ev.set_defaults(func=cmd_evidence_review)
    p_rq = sub.add_parser('review-queue', help='tool review priority under participation, final-round presence and call count')
    p_rq.add_argument('--file', required=True, help='request CSV or JSONL')
    p_rq.add_argument('--bootstrap', type=int, default=2000)
    p_rq.add_argument('--seed', type=int, default=20261129)
    p_rq.add_argument('--json', action='store_true')
    p_rq.add_argument('--markdown', default=None, help='write the review-queue report here')
    p_rq.set_defaults(func=cmd_review_queue)
    p_cc = sub.add_parser('control-coverage', help='control-path coverage and post-stop spend; detection, warning, stop and avoided spend stay separate')
    p_cc.add_argument('--case', required=True, help='verovo.control-coverage/1 JSON')
    p_cc.add_argument('--json', action='store_true')
    p_cc.add_argument('--markdown', default=None, help='write the control-coverage report here')
    p_cc.set_defaults(func=cmd_control_coverage)
    p_ep = sub.add_parser('experiment-pairs', help='paired tool experiment: exact McNemar, paired bootstrap and proxy decision disagreement')
    p_ep.add_argument('--case', required=True, help='verovo.paired-experiment/1 JSON')
    p_ep.add_argument('--iterations', type=int, default=10000)
    p_ep.add_argument('--seed', type=int, default=20261129)
    p_ep.add_argument('--json', action='store_true')
    p_ep.add_argument('--markdown', default=None, help='write the paired-experiment report here')
    p_ep.set_defaults(func=cmd_experiment_pairs)
    p_du = sub.add_parser('decision-utility', help='offline held-out strategy comparison; no production routing')
    p_du.add_argument('--case', required=True, help='verovo.decision-utility/1 JSON')
    p_du.add_argument('--json', action='store_true')
    p_du.add_argument('--markdown', default=None, help='write the decision-utility report here')
    p_du.set_defaults(func=cmd_decision_utility)
    p_tpl = sub.add_parser('template', help='engagement templates: mapping fingerprint + contract overlay + boundary cases — the reusable method, never client data')
    p_tpl.add_argument('--dir', default='engagement-templates', help='template directory (default ./engagement-templates)')
    p_tpl.add_argument('--export', dest='template_export', action='store_true', help='export a new template (with --vendor)')
    p_tpl.add_argument('--vendor', default=None)
    p_tpl.add_argument('--fingerprint', default=None, help='mapping fingerprint from `prepare`')
    p_tpl.add_argument('--contract', metavar='JSON', default=None, help='buyer contract overlay to embed')
    p_tpl.add_argument('--boundary', metavar='JSON', default=None, help='boundary cases JSON: [{name?, columns, expected_3state}]')
    p_tpl.add_argument('--note', default=None)
    p_tpl.set_defaults(func=cmd_template)
    p_com = sub.add_parser('commerce-ledger', help='merchant-side measurement receipt for the agent-commerce chain (F2.5): invocation/order/payment/refund logs in, metric+value+evidence table out, materiality vs the naive dashboard view')
    p_com.add_argument('--events', required=True, help='agent commerce events JSONL (commerce profile)')
    p_com.add_argument('--orders', required=True, help='merchant order log CSV: order_id,agent_operation_id,amount,currency,status,created_at[,idempotency_key]')
    return (p_com,)
