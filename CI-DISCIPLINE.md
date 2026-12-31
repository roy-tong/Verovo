# CI 纪律：测试先行

> 2026-09-19 订立。根因：三轮同型 bug（半截子签名重构、lab 模块搬运遗漏、action.yml
> 拼写错误）的根因都是声称完成前没有跑 `python3 -m unittest discover -s tests`。

## 规则

1. **任何变更推送前 MUST 跑单元测试并全绿**：
   ```bash
   cd healthcheck && python3 -m unittest discover -s tests
   ```
   `selftest` 子命令（校验 adapter + fixture 契约）不是单元测试的替代品——两套都要过。

2. **新功能 = 新测试**。新增一个检查/模块/CLI 子命令，必须在同一推送中包含 ≥1 个测试。
   - 新 check 函数 → `tests/test_checks.py` 加 ≥1 个断言
   - 新 CLI 子命令 → `tests/test_cli.py` 加命令解析和冒烟
   - 新模块 → 建 `tests/test_<module>.py`

3. **基线**：以 main 最新一次全绿运行为准（数字只增不减；写死会过时——2026-09-19 为 182）。性能目标 ≤0.1s/10tests。

4. **CI 红 = 阻断**
   - 推送前发现 CI 红了先修绿再合
   - 因为自己没跑测试 → 违规可追溯

## 例外

- README / 文档 / YAML 格式类变更：不需要新测试
- 紧急修复（CI 已红）：先修绿，再补测试

## 5. 发布列车、标签不可变与接口 Golden 快照（2026-12-31 增补）

1. **标签不可变**：GitHub Rulesets `immutable-version-tags`（`refs/tags/v*` 禁 `update`、禁 `deletion`，`bypass_actors=[]`）已在服务端锁定；禁止删 tag 重打。`release/*` 分支由 `release-branches-no-force-push` 禁强推。
2. **稳定版列车**：常规特性走双周 Minor 发版列车合并；Patch 版本只承载缺陷修复与安全修复。CLI 子命令/参数集、`review` JSON 契约、MCP 工具名与 `share` 白名单键由 `healthcheck/tests/test_packaging_and_governance.py` 的 Golden Snapshot 钉住；有意变更契约时显式运行 `VEROVO_UPDATE_GOLDEN_SNAPSHOT=1` 更新快照并写进 PR 描述，不得在 CI 默认流程自动改写基线。
3. **PR 并发抑制与快慢分层**：`conformance.yml` 对同一 PR 新推送启用 `cancel-in-progress`，取消过期的多波排队运行；`main` push 永不自动取消。常规 PR 必需上下文名称保持不变（中位墙钟约 60–80 秒）；额外 Python 版本 `3.10/3.12/3.13` 由非阻塞 `python-compat` job 覆盖。
4. **文档与安装钉住同步**：`documentation-consistency` 每次运行 `scripts/sync_readme_install.py --check`（README `verovo==` 钉住必须等于 `__version__`，禁止硬编码 Star 数）与 `scripts/check_doc_links.py`（防 Issue #84 类相对链接断链回归）。
5. **根目录白名单**：`tests/test_packaging_and_governance.py` 钉住顶层目录与根文件集合；禁止向仓库根目录新增未登记目录、`.command` 或临时 `.html` 报告（历史两份 demo 报告仅作白名单存量，不新增同类）。
