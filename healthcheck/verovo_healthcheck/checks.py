"""Deterministic checks: coverage overview + three check families.

HC-01 duplicate-records  — byte-identical lines, duplicated call_ids, and the
                           format's by-design dual-stream recording disclosed.
HC-02 retry-amplification — same-command failure→retry chains (attempts vs
                           logical operations).
HC-03 tool-error-runs     — consecutive same-tool failures.

Verdicts: ok | finding | unprovable | info. A session whose logs cannot decide
a check makes the check UNPROVABLE for that session — never silently ok.
"""
from collections import defaultdict
import os
from typing import Dict, List, Tuple

from .model import (CheckResult, Evidence, Finding, Overview, RetryChain,
                    SessionRecord)

ERROR_RUN_MIN = 3          # consecutive same-tool failures needed for HC-03
MAX_EVIDENCE = 50

# 一次检查的四种判决。文档上一行就写着这四个词，但代码里它们只以字面量形式散在
# 二十来处 `res.status = "..."` 里，没有一处声明"合法判决有哪些"。收在这里之后
# `ovo-acceptance/contracts/family-vocabulary.json` 的
# `local_vocabularies.verovo.checks.verdicts` 才能按集合比对它。
# "unknown" 不在这张表里：它是会话记录本身的解析状态（见 `_session_key` 附近），
# 不是一次检查的判决。
VERDICTS = ("ok", "finding", "unprovable", "info")


# ---------------------------------------------------------------- HC-02 core


# ---------------------------------------------------------------- HC-04 core


# ---------------------------------------------------------------- HC-05 core


# ---------------------------------------------------------------- HC-06 core

import types as _types
import importlib as _importlib
from dataclasses import MISSING as _LAZY_DEFAULT
_part_0 = _importlib.import_module('verovo_healthcheck.checks_parts.part_1')
_part_1 = _importlib.import_module('verovo_healthcheck.checks_parts.part_2')
_part_2 = _importlib.import_module('verovo_healthcheck.checks_parts.part_3')
_part_3 = _importlib.import_module('verovo_healthcheck.checks_parts.part_4')
def _bind_local(value,g):
    if not isinstance(value,_types.FunctionType): return value
    fn=_types.FunctionType(value.__code__,g,value.__name__,value.__defaults__,value.__closure__)
    fn.__kwdefaults__=value.__kwdefaults__;fn.__annotations__=dict(getattr(value,'__annotations__',{}));fn.__dict__.update(getattr(value,'__dict__',{}))
    return fn
_g=globals()
for _n in ['_short', '_session_key', '_exec_equivalent', '_canonical_execs', '_canonical_calls', '_latest_snapshot', 'build_overview', '_project_breakdown', 'session_summaries', 'retry_chains_for_session', 'all_retry_chains']:
    _v=getattr(_part_0,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_0,_n,_v);_g[_n]=_v
for _n in ['check_operation_resolution_coverage', 'check_cache_accounting_cross_check', 'check_token_accounting_stability']:
    _v=getattr(_part_1,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_1,_n,_v);_g[_n]=_v
for _n in ['check_duplicate_records', 'check_retry_amplification', 'check_tool_error_runs', 'coverage_findings']:
    _v=getattr(_part_2,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_2,_n,_v);_g[_n]=_v
for _n in ['run_checks']:
    _v=getattr(_part_3,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_3,_n,_v);_g[_n]=_v
del _n, _v
