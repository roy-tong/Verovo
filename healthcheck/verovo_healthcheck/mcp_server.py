"""verovo-mcp — minimal buyer-side MCP server (stdio JSON-RPC 2.0, zero deps).

Exposes the buyer review and economics entry points as agent tools. Local reads
and computation are allowed, plus explicitly named local state/output files:

  verovo_economics_ops  monitor local usage state, return advisory budget
                         signals, review observed optimization changes, or
                         export a shared tool-value experiment contract
  verovo_telemetry_import reconcile telemetry and optionally project explicit
                         identity mappings into partitioned task economics
  verovo_review          run a buyer review from a task file (or the synthetic
                         sample); returns lanes, per-criterion verdicts,
                         conclusion levels (rule consistency / evidence
                         credibility / buyer decision) and the boundary text
  verovo_review_template the deliberately incomplete task template (an agent
                         fills scope/criteria; it must not invent rules)
  verovo_recount         Tier 1 recount: apply a vendor's own published rules
                         to a counts-only export (or the bundled sample)

Deliberately NOT exposed: network access, dispute submission, supplier contact,
external runtime control, or automatic rollback. The buyer decision (Level 3)
stays with the human; `dispute`/`recovery` remain CLI-only human-driven flows.

Run: `verovo-mcp` (console script) or `python3 -m verovo_healthcheck.mcp_server`.
"""
import json
import os
import sys
from pathlib import Path

from . import __version__
from . import review
from . import invoice_intake
from . import period_intake
from . import optimization
from . import budget_control
from . import budget_recovery
from . import control_receipt
from . import experiment_export
from . import experiment_runner
from verovo_local_runner import run_process
from . import monitor_state
from . import monitor_series
from . import monitor_alerts
from . import alert_resolution
from . import spend_forecast
from . import optimization_review
from . import optimization_loop
from . import human_baseline
from . import tool_value
from . import tool_metrics
from . import evidence_review
from . import control_coverage
from . import experiment_pairs
from . import decision_utility
from . import telemetry_adapter
from . import telemetry_identity
from . import family_economics
from . import vendors as vendors_mod

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "verovo_invoice_intake",
        "description": "Read a local supplier invoice through optional invoice2data. "
                       "Returns an unreviewed source-hashed draft, NEVER books a cost "
                       "or claims invoice authenticity.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": {"type": "string", "description": "local invoice path"},
            },
            "required": ["file"],
        },
    },
    {
        "name": "verovo_period_intake",
        "description": "Assemble a task-economics case from a local billing-period bundle "
                       "(manifest + traces/bills/outcomes). Returns the case and an intake "
                       "report that keeps unallocated, mismatched and unverified rows as open "
                       "items; no network, no guessed tax/FX, no booking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bundle": {"type": "string", "description": "local directory with manifest.json"},
            },
            "required": ["bundle"],
        },
    },
    {
        "name": "verovo_telemetry_import",
        "description": "Read OTel, LiteLLM, ccusage, OpenAI, Anthropic, Langfuse, Bedrock, or OVO family telemetry/usage/receipt/acceptance "
                       "files with complete row reconciliation. Optional explicit identity mappings "
                       "produce provenance-bearing Request/Span/Attempt/Operation/Task edges and "
                       "task/grain/currency economics partitions; unresolved, ambiguous and unknown "
                       "records stay open. Never a verified bill.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": {"type": "string", "description": "local telemetry JSON, JSONL or CSV path"},
                "source": {"type": "string", "enum": list(telemetry_adapter.PARSERS.keys())},
                "mappings": {"type": ["string", "object"],
                             "description": "explicit identity mapping object or local JSON path"},
            },
            "required": ["file", "source"],
        },
    },
    {
        "name": "verovo_optimize",
        "description": "Cost drivers plus ROI-driven proposals for a local case, with optional "
                       "explicit scenario simulation; when policy is supplied, compile a read-only "
                       "draft verovo.routing-profile/1. Never auto-applied or activated.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "case": {"type": "string", "description": "task-economics case JSON, or route-bench case for profile compilation"},
                "scenario": {"type": "string", "description": "optional scenario JSON path"},
                "policy": {"type": ["string", "object"],
                           "description": "optional budget/certification policy object or local JSON path for draft routing profile"},
            },
            "required": ["case"],
        },
    },
    {
        "name": "verovo_economics_ops",
        "description": "Run local spend monitoring, advisory budget checks, optimization "
                       "review, or shared tool-value experiment export. Only explicit local "
                       "state/output paths are written. No network, external enforcement, "
                       "automatic rollback, supplier contact, causal claim, or realized-saving claim.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": [
                    "monitor_track", "monitor_freeze_baseline", "monitor_series", "monitor_notify", "monitor_forecast", "alert_resolution", "budget_check", "budget_verify", "budget_resume",
                    "optimize_verify", "optimization_loop_create", "optimization_loop_tick", "optimization_loop_status",
                    "optimization_loop_strategy", "optimization_loop_pause", "optimization_loop_resume", "human_baseline", "experiment_run",
                    "tool_value_analyze", "tool_value_export",
                    "evidence_review", "review_queue", "control_coverage",
                    "experiment_pairs", "decision_utility",
                    "family_economics", "cycle_reuse",
                ]},
                "file": {"type": "string", "description": "local usage/task JSONL or CSV path"},
                "files": {"type": "array", "items": {"type": "string"},
                          "description": "family_economics: local telemetry/OVO JSON/JSONL paths"},
                "verified_invoices": {"type": "array", "items": {"type": "string"},
                                      "description": "family_economics: optional verified invoice or close-report JSON paths"},
                "include_local_runtime": {"type": "boolean",
                                          "description": "family_economics: include read-only local Codex/Claude aggregate probe"},
                "subaction": {"type": "string", "enum": ["carry_forward", "compare", "presets"],
                              "description": "cycle_reuse: carry_forward, compare, or presets"},
                "prior_case": {"type": "string", "description": "cycle_reuse: prior PeriodCase directory"},
                "current_case": {"type": "string", "description": "cycle_reuse: current PeriodCase directory for compare"},
                "new_period_id": {"type": "string", "description": "cycle_reuse: new period id for carry_forward"},
                "force_reconfirm": {"type": "boolean", "description": "cycle_reuse: force reconfirmation on carry_forward"},
                "case": {"type": "string", "description": "local evidence, control-coverage, paired-experiment or decision-utility case JSON path"},
                "economics_case": {"type": "string", "description": "canonical task-economics case JSON for derived tool-value input"},
                "state": {"type": "string", "description": "local monitoring state JSON path"},
                "dir": {"type": "string", "description": "existing local optimization-loop directory"},
                "planning": {"type": "object", "description": "strategy window, observations and optional host proposal"},
                "at": {"type": "string", "description": "optimization-loop current timezone-aware ISO timestamp"},
                "budget": {"type": "string", "description": "local spend-budget JSON path"},
                "decision": {"type": "string", "description": "local spend-control-decision JSON path"},
                "receipt": {"type": "string", "description": "local spend-control-receipt JSON path"},
                "recovery": {"type": "string", "description": "local spend-budget-recovery JSON path"},
                "baseline": {"type": "string", "description": "local baseline task JSONL/CSV path"},
                "final": {"type": "string", "description": "local final task JSONL/CSV path"},
                "human": {"type": "string", "description": "human-baseline human task JSONL/CSV path"},
                "agent": {"type": "string", "description": "human-baseline agent task JSONL/CSV path"},
                "contract": {"type": "string", "description": "local optimization-review JSON path"},
                "design": {"type": "string", "description": "local experiment-design JSON path"},
                "out": {"type": "string", "description": "new local experiment-contract JSON or alert-outbox JSONL path"},
                "alert_id": {"type": "string", "description": "alert_resolution: alert id in file"},
                "registry": {"type": ["string", "object"],
                             "description": "alert_resolution: authorized local registry path or object"},
                "granularity": {"type": "string", "enum": ["minute", "hour", "day"],
                                "description": "monitor_series UTC bucket size"},
                "scope": {"type": "object", "description": "monitor_series optional task_id/tool/model scope"},
                "start": {"type": "string", "description": "monitor_series inclusive ISO start"},
                "end": {"type": "string", "description": "monitor_series exclusive ISO end"},
                "severity": {"type": "string", "enum": ["low", "medium", "high"],
                             "description": "monitor_notify: minimum anomaly severity"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "verovo_review",
        "description": "Run a scoped buyer review (charges / delivery as separate "
                       "conclusions) from a local task file, or the synthetic demo "
                       "sample. Read-only: local JSON in, verdicts out. Verdicts are "
                       "PASS/FAIL/UNPROVABLE per criterion; conclusion levels state "
                       "what the run establishes (rule consistency) and what it does "
                       "not (evidence credibility, buyer decision).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_path": {"type": "string",
                              "description": "path to a buyer-review task JSON "
                                             "(see verovo_review_template)"},
                "sample": {"type": "boolean", "default": False,
                           "description": "run the bundled synthetic demo task"},
            },
        },
    },
    {
        "name": "verovo_review_template",
        "description": "The deliberately incomplete buyer-review task template. "
                       "An agent fills scope and criteria from the buyer's contract "
                       "and authorized observations; it must not invent rules, "
                       "versions or missing facts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "verovo_recount",
        "description": "Tier 1 recount: apply a vendor's own published billing "
                       "rules to a counts-only export CSV (local read + arithmetic). "
                       "Use --sample via sample=true for the bundled demo. Vendor ids "
                       "are listed by the CLI (`verovo recount --list-vendors`).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sample": {"type": "boolean", "default": False},
                "export_path": {"type": "string",
                                "description": "path to the counts-only export CSV"},
                "vendor": {"type": "string", "default": "zendesk"},
            },
        },
    },
]


def _text(payload):
    if isinstance(payload, dict) and isinstance(payload.get("task_result"), dict) and "c01_bundle" not in payload:
        try:
            from . import contracts as _contracts
            payload = dict(payload)
            payload["c01_bundle"] = _contracts.export_c01_from_task_result(
                payload["task_result"],
                period=str(payload.get("period") or "2026-12"),
                authorization_ref=str(payload.get("authorization_ref") or ""),
            )
        except Exception:  # noqa: BLE001 - optional when ovo_acceptance is absent
            pass
    return {"content": [{"type": "text",
                         "text": json.dumps(payload, ensure_ascii=False, indent=1)}]}


def _err(message):
    return {"content": [{"type": "text", "text": str(message)}], "isError": True}


def _run_review(args):
    sample = bool(args.get("sample"))
    task_path = args.get("task_path")
    if sample and task_path:
        return _err("sample and task_path are mutually exclusive")
    if not sample and not task_path:
        return _err("provide task_path or sample=true")
    if sample:
        demo = os.path.join(os.path.dirname(os.path.abspath(review.__file__)),
                            "demo", "buyer-review.json")
        task_path = demo
    result = review.evaluate(task_path, synthetic=sample)
    return _text({
        "result": result,
        "report_text": review.report_text(result),
    })


def _run_recount(args):
    export_path = args.get("export_path")
    if args.get("sample"):
        if export_path:
            return _err("sample and export_path are mutually exclusive")
        export_path = os.path.join(
            os.path.dirname(os.path.abspath(vendors_mod.__file__)),
            "demo", "sample-recount-export.csv")
    if not export_path:
        return _err("provide export_path or sample=true")
    vendor = args.get("vendor") or "zendesk"
    export = vendors_mod.load_export(export_path)
    result = vendors_mod.recount(export, vendor)
    return _text({
        "vendor": vendor,
        "export": export_path,
        "result": result,
        "report_text": vendors_mod.recount_report(result),
    })


def _run_economics_ops(args):
    action = args.get("action")
    required = {
        "monitor_track": ("file", "state"),
        "monitor_freeze_baseline": ("file", "state"),
        "monitor_series": ("state",),
        "monitor_notify": ("state", "out"),
        "monitor_forecast": ("state", "contract"),
        "alert_resolution": ("file", "alert_id"),
        "budget_check": ("state", "budget"),
        "budget_verify": ("state", "decision", "receipt"),
        "budget_resume": ("state", "budget", "recovery", "out"),
        "optimize_verify": ("baseline", "final", "contract"),
        "optimization_loop_create": ("contract", "out"),
        "optimization_loop_tick": ("dir",),
        "optimization_loop_status": ("dir",),
        "optimization_loop_strategy": ("dir",),
        "optimization_loop_pause": ("dir",),
        "optimization_loop_resume": ("dir",),
        "human_baseline": ("human", "agent", "contract"),
        "experiment_run": ("contract", "out"),
        "tool_value_analyze": (),
        "tool_value_export": ("file", "design", "out"),
        "evidence_review": ("case",),
        "review_queue": ("file",),
        "control_coverage": ("case",),
        "experiment_pairs": ("case",),
        "decision_utility": ("case",),
        "family_economics": (),
        "cycle_reuse": (),
    }
    if action not in required:
        return _err("unknown economics action: %s" % action)
    missing = [key for key in required[action] if not args.get(key)]
    if missing:
        return _err("%s requires: %s" % (action, ", ".join(missing)))
    if action == "tool_value_analyze" and bool(args.get("file")) == bool(args.get("economics_case")):
        return _err("tool_value_analyze requires exactly one of file or economics_case")
    if action in ("monitor_track", "monitor_freeze_baseline"):
        return _text(monitor_state.track_file(
            args["file"], args["state"],
            freeze=action == "monitor_freeze_baseline"))
    if action == "budget_check":
        budget = json.loads(Path(args["budget"]).read_text(encoding="utf-8"))
        return _text(budget_control.evaluate(args["state"], budget))
    if action == "budget_verify":
        decision = json.loads(Path(args["decision"]).read_text(encoding="utf-8"))
        receipt = json.loads(Path(args["receipt"]).read_text(encoding="utf-8"))
        return _text(control_receipt.evaluate(args["state"], decision, receipt))
    if action == "budget_resume":
        budget = json.loads(Path(args["budget"]).read_text(encoding="utf-8"))
        recovery = json.loads(Path(args["recovery"]).read_text(encoding="utf-8"))
        return _text(budget_recovery.evaluate(args["state"], budget, recovery, args["out"]))
    if action == "monitor_series":
        return _text(monitor_series.build(
            args["state"], granularity=args.get("granularity") or "day",
            scope=args.get("scope") or {}, start=args.get("start") or None,
            end=args.get("end") or None))
    if action == "monitor_notify":
        return _text(monitor_alerts.emit(
            args["state"], args["out"], min_severity=args.get("severity") or "low"))
    if action == "monitor_forecast":
        spec = json.loads(Path(args["contract"]).read_text(encoding="utf-8"))
        return _text(spend_forecast.evaluate(args["state"], spec))
    if action == "alert_resolution":
        alert = alert_resolution.load_alert(args["file"], args["alert_id"])
        registry = args.get("registry")
        if isinstance(registry, str) and registry.strip():
            registry = alert_resolution.load_registry(registry)
        if registry is not None and not isinstance(registry, dict):
            raise ValueError("registry must be a path or an object")
        return _text(alert_resolution.from_alert(alert, registry=registry))
    if action == "experiment_run":
        spec = json.loads(Path(args["contract"]).read_text(encoding="utf-8"))
        return _text(experiment_runner.run(spec, args["out"], process_runner=run_process))
    if action == "human_baseline":
        contract = json.loads(Path(args["contract"]).read_text(encoding="utf-8"))
        return _text(human_baseline.evaluate(args["human"], args["agent"], contract))
    if action == "evidence_review":
        return _text(evidence_review.evaluate(evidence_review.load_case(args["case"])))
    if action == "review_queue":
        return _text(tool_metrics.analyze(tool_metrics.load_requests(args["file"])))
    if action == "control_coverage":
        return _text(control_coverage.evaluate(control_coverage.load_case(args["case"])))
    if action == "experiment_pairs":
        return _text(experiment_pairs.evaluate(experiment_pairs.load_case(args["case"])))
    if action == "decision_utility":
        return _text(decision_utility.evaluate(decision_utility.load_case(args["case"])))
    if action == "family_economics":
        paths = list(args.get("files") or [])
        if args.get("file"):
            paths.append(args["file"])
        records = []
        for path in paths:
            records.extend(family_economics.load_observations_from_path(path))
        invoices = (family_economics.load_verified_invoices(args["verified_invoices"])
                    if args.get("verified_invoices") else [])
        report = family_economics.analyze_family_economics(
            records, verified_invoices=invoices,
            include_local_runtime=bool(args.get("include_local_runtime")))
        if args.get("out"):
            Path(args["out"]).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return _text(report)
    if action == "cycle_reuse":
        try:
            from buyer_ledger import cycle_reuse as cycle_mod
        except ImportError:
            sibling = Path(__file__).resolve().parents[2] / "buyer-ledger"
            if (sibling / "buyer_ledger" / "cycle_reuse.py").is_file() and str(sibling) not in sys.path:
                sys.path.insert(0, str(sibling))
            from buyer_ledger import cycle_reuse as cycle_mod
        sub = args.get("subaction") or "presets"
        if sub == "carry_forward":
            for req in ("prior_case", "new_period_id", "out", "start", "end"):
                if not args.get(req):
                    return _err("cycle_reuse carry_forward requires: %s" % req)
            return _text(cycle_mod.carry_forward_period(
                args["prior_case"], args["new_period_id"], args["out"],
                effective_start=args["start"], effective_end=args["end"],
                force_reconfirm=bool(args.get("force_reconfirm"))))
        if sub == "compare":
            if not args.get("prior_case") or not args.get("current_case"):
                return _err("cycle_reuse compare requires: prior_case, current_case")
            return _text(cycle_mod.compare_period_cases(
                args["prior_case"], args["current_case"]))
        if sub == "presets":
            return _text(cycle_mod.extended_presets())
        return _err("unknown cycle_reuse subaction: %s" % sub)
    if action == "optimize_verify":
        baseline = tool_value.load_tasks(args["baseline"])
        final = tool_value.load_tasks(args["final"])
        contract = json.loads(Path(args["contract"]).read_text(encoding="utf-8"))
        return _text(optimization_review.evaluate(baseline, final, contract))
    if action.startswith("optimization_loop_"):
        loop_action = action.replace("optimization_loop_", "")
        if loop_action == "create":
            spec = json.loads(Path(args["contract"]).read_text(encoding="utf-8"))
            return _text(optimization_loop.create(spec, args["out"]))
        if loop_action == "strategy":
            return _text(optimization_loop.strategy(args["dir"], args.get("planning"), now=args.get("at") or ""))
        if loop_action == "tick":
            return _text(optimization_loop.tick(args["dir"], now=args.get("at") or ""))
        if loop_action == "status":
            return _text(optimization_loop.status(args["dir"], now=args.get("at") or ""))
        return _text(optimization_loop.set_paused(
            args["dir"], loop_action == "pause", now=args.get("at") or ""))
    tasks = (tool_value.load_economics(args["economics_case"]) if args.get("economics_case")
             else tool_value.load_tasks(args["file"]))
    if action == "tool_value_analyze":
        return _text(tool_value.analyze(tasks))
    analysis = tool_value.analyze(tasks)
    design = json.loads(Path(args["design"]).read_text(encoding="utf-8"))
    document = experiment_export.from_tool_value(
        tasks, analysis, args["file"], design, __version__)
    out = experiment_export.write_new(document, args["out"])
    return _text({
        "status": "exported",
        "schema": document["schema"],
        "experiment_id": document["experiment_id"],
        "observations": len(document["observations"]),
        "outcome": document["outcome"]["status"],
        "path": str(out),
    })


def call_tool(name, args):
    if name == "verovo_economics_ops":
        return _run_economics_ops(args)
    if name == "verovo_invoice_intake":
        if not args.get("file"):
            return _err("provide a local invoice file")
        return _text(invoice_intake.extract_invoice(args["file"]))
    if name == "verovo_period_intake":
        if not args.get("bundle"):
            return _err("provide a bundle directory with manifest.json")
        return _text(period_intake.intake(args["bundle"]))
    if name == "verovo_telemetry_import":
        if not args.get("file") or not args.get("source"):
            return _err("provide file and source")
        batch = telemetry_adapter.load(Path(args["file"]), args["source"], strict=False)
        mappings = args.get("mappings")
        if isinstance(mappings, str) and mappings.strip():
            mappings = json.loads(Path(mappings).read_text(encoding="utf-8"))
        if mappings is None:
            return _text(batch)
        if not isinstance(mappings, dict):
            return _err("mappings must be an object or local JSON path")
        result = telemetry_identity.associate(batch, mappings)
        result["batch"] = batch
        return _text(result)
    if name == "verovo_compile_routing_profile" or (name == "verovo_optimize" and args.get("policy") is not None):
        if not args.get("case") or not args.get("policy"):
            return _err("provide a route benchmark and budget policy")
        benchmark = json.loads(Path(args["case"]).read_text(encoding="utf-8"))
        policy = args["policy"]
        if isinstance(policy, str):
            policy = json.loads(Path(policy).read_text(encoding="utf-8"))
        if not isinstance(policy, dict):
            return _err("policy must be an object or local JSON path")
        return _text(optimization.compile_routing_profile(benchmark, policy))
    if name == "verovo_optimize":
        if not args.get("case"):
            return _err("provide a case JSON path")
        case = json.loads(Path(args["case"]).read_text(encoding="utf-8"))
        scenarios = None
        if args.get("scenario"):
            scenarios = json.loads(Path(args["scenario"]).read_text(encoding="utf-8"))
        return _text(optimization.propose(case, scenarios=scenarios))
    if name == "verovo_review":
        return _run_review(args)
    if name == "verovo_review_template":
        return _text(review.template())
    if name == "verovo_recount":
        return _run_recount(args)
    return _err("unknown tool: %s" % name)


class _McpParamError(ValueError):
    def __init__(self, message, field="arguments", missing=None, allowed=None):
        super().__init__(message)
        self.field = field
        self.missing = missing or []
        self.allowed = allowed


def _validate_tool_params(name, args):
    tool = next((t for t in TOOLS if t.get("name") == name), None)
    if tool is None:
        return
    if not isinstance(args, dict):
        raise _McpParamError("arguments must be an object", "arguments")
    schema = tool.get("inputSchema") or {}
    props = schema.get("properties") or {}
    missing = [k for k in (schema.get("required") or []) if args.get(k) is None or (isinstance(args.get(k), str) and not args.get(k).strip())]
    if missing:
        raise _McpParamError("missing required parameters: " + ", ".join(missing), "arguments." + missing[0], ["arguments." + k for k in missing])
    type_map = {"string": str, "object": dict, "array": list, "boolean": bool, "integer": int, "number": (int, float)}
    for key, spec in props.items():
        if key not in args or args[key] is None:
            continue
        value = args[key]
        jtype = spec.get("type")
        types = jtype if isinstance(jtype, list) else ([jtype] if jtype else [])
        type_ok = any(
            candidate in type_map
            and isinstance(value, type_map[candidate])
            and not (candidate in ("integer", "number") and isinstance(value, bool))
            for candidate in types
        )
        if types and not type_ok:
            raise _McpParamError("invalid parameter type: " + key, "arguments." + key)
        if spec.get("enum") and value not in spec["enum"]:
            raise _McpParamError("value not in allowed enum: " + key, "arguments." + key, allowed=spec["enum"])


def handle(message):
    method = message.get("method", "")
    mid = message.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "verovo-mcp", "version": __version__},
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            _validate_tool_params(message.get("params", {}).get("name"), (message.get("params") or {}).get("arguments", {}))
        except _McpParamError as exc:
            data = {"field": exc.field}
            if exc.missing:
                data["missing"] = exc.missing
            if exc.allowed is not None:
                data["allowed"] = exc.allowed
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": str(exc), "data": data}}
        try:
            result = call_tool(message["params"]["name"],
                               message["params"].get("arguments", {}))
        except Exception as exc:  # surface as tool error, not a crash
            result = _err("%s: %s" % (type(exc).__name__, exc))
        return {"jsonrpc": "2.0", "id": mid, "result": result}
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": "method not found: %s" % method}}
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
