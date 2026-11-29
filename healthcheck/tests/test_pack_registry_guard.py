#!/usr/bin/env python3
"""不变量注册表与实现的守卫：声明的 supported 集合必须真的被计算。

`pack_invariants.json` 是这批一致性检查的正本。它一旦和代码脱钩，
就退化成一份文档——而且是一条**看不见的**退化：报告里少一行，汇总仍然 "all PASS"。

`test_pack_selftest.py` 已经保证两份 JSON 副本相等（打包件 vs `conformance/pack/`）；
这里补的是第三份副本：`pack.py` 里硬编码的那些不变量 id。
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import unittest
from pathlib import Path

from verovo_healthcheck import pack

ROOT = Path(__file__).resolve().parents[2]
PACK_SRC = ROOT / "healthcheck" / "verovo_healthcheck" / "pack.py"


def _supported_ids() -> set:
    return {inv["id"] for inv in pack.REGISTRY["invariants"]
            if inv["status"] == "supported"}


def _implemented_ids() -> set:
    """`pack.py` 里实际给结果赋值的 id（`r["<id>"] = ...`）。"""
    source = PACK_SRC.read_text(encoding="utf-8")
    return set(re.findall(r'r\["([a-z][a-z0-9-]+)"\]\s*=', source))


class RegistryMatchesImplementationTest(unittest.TestCase):
    def test_registry_only_names_invariants_the_pack_computes(self):
        missing = sorted(_supported_ids() - _implemented_ids())
        self.assertEqual([], missing,
                         "这些不变量声明为 supported，但 pack.py 里没有任何计算：%r" % (missing,))

    def test_the_pack_computes_nothing_the_registry_does_not_declare(self):
        undeclared = sorted(_implemented_ids() - {inv["id"] for inv in pack.REGISTRY["invariants"]})
        self.assertEqual([], undeclared,
                         "pack.py 计算了未在注册表声明的不变量：%r" % (undeclared,))

    def test_every_invariant_is_either_supported_or_explicitly_excluded(self):
        """not-supported 的必须带 reason，否则报告里那行解释是空的。"""
        for inv in pack.REGISTRY["invariants"]:
            if inv["status"] == "not-supported":
                self.assertTrue(str(inv.get("reason") or "").strip(), inv["id"])
            else:
                self.assertEqual("supported", inv["status"], inv["id"])


class MissingResultIsLoudTest(unittest.TestCase):
    def test_a_supported_invariant_without_a_result_is_filled_as_unprovable(self):
        """模拟"注册表加了 supported、代码忘了改"：必须显式记 UNPROVABLE，不能静默跳过。"""
        result = {"execution-grain": {"verdict": pack.PASS}}
        pack._fill_unimplemented(result)  # noqa: SLF001
        for inv_id in _supported_ids():
            self.assertIn(inv_id, result)
        filled = result["retry-reconciliation"]
        self.assertEqual(pack.UNPROVABLE, filled["verdict"])
        self.assertIn("registry and the implementation disagree", filled["reason"])

    def test_report_counts_the_filled_gap_instead_of_dropping_the_line(self):
        result = {"cell": ["x", 0], "evidence-boundary": {"verdict": pack.PASS}}
        pack._fill_unimplemented(result)  # noqa: SLF001
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            text, counts = pack.human_report([result], [], False, pack.REGISTRY)
        body = text if isinstance(text, str) else "\n".join(text)
        for inv_id in _supported_ids():
            self.assertIn(inv_id, body, inv_id)
        self.assertIn("UNPROVABLE", body)
        self.assertGreater(counts.get(pack.UNPROVABLE, 0), 0)

    def test_a_result_built_elsewhere_is_never_silently_swallowed(self):
        """`human_report` 自己也要兜住：没有结果的声明计入 UNPROVABLE，不 continue 掉。"""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            text, counts = pack.human_report([{"cell": ["x", 0]}], [], False, pack.REGISTRY)
        body = text if isinstance(text, str) else "\n".join(text)
        self.assertIn("NO RESULT (declared supported)", body)
        self.assertEqual(len(_supported_ids()), counts.get(pack.UNPROVABLE, 0))


if __name__ == "__main__":
    unittest.main()
