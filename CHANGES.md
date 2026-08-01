# 更新日志（CHANGES）

## v2.0.1（2026-08-01）——联网核验现行法条
- **新增联网核验模式**：C18 抓取器新增 `--verify-only <ID> --article 条号`，从国家法律法规数据库同时读取列表接口 `sxx` 与详情接口 `status` 两个字段，校验"现行有效 + 条号存在性"；冲突或失败一律标 `[待核验]`，绝不编造。
- **新增配套子命令**：`--diff <ID> --local 文件`（官网 vs 本地库比对）、`--check-all --manifest 清单`（批量巡检效力状态）。
- **新增离线测试**：`references/18-legal-scraper/tests/test_scraper_mock.py`，25 项 mock 测试覆盖核验/定点抓取/比对/巡检/防编造，无需联网即可回归。
- **新增方案文档**：`docs/statute-fetching-solution.md`（三层法条获取漏斗：pkulaw ＞ 国家法律法规数据库 ＞ 离线库）。
- **抓取器改纯标准库 urllib**：不再依赖系统 `curl`。
- SKILL.md / README.md / INSTALL.md 同步更新检索流程、能力表与安装说明。
- **本合并版额外保留"法条自动注入（C26 · RAG）"层**（来自本地 fix/auto-inject-statutes）：`lookup_statute.py` 已升级为 IDF 加权检索、覆盖 C15/C16/C17/C21-C25 全部离线库；新增宿主自动注入脚本 `references/20-statute-lookup/agent_run.py`；SKILL.md 含"法条自动注入·第 0 步"铁律。

## v2.0.0（2026-07-31）
- 重构 SKILL 主逻辑为 C1–C25 能力路由；新增 C15 实体法条文库、C16《民法典》全文离线库、C17 司法解释索引、C18 官方抓取器、C19 pkulaw 在线检索、C20 离线检索工具、C21–C25 部门法核心条文库。
- 新增"直答模式 / 引导式 Intake 模式"双工作流；法条引用强制先检索再结论。
