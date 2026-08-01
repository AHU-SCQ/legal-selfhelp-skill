"""法条检索服务:复用 skill 的 StatuteIndex,并做口语→法言法语关键词扩充。

扩充逻辑只存在于 Web 端,不改动 skill 本体(lookup_statute.py 原样复用):
检索时把口语触发词映射的法言法语关键词并入查询串,让 IDF 打分同时命中
法律原文措辞,显著提升"借钱不还/买到假货"这类大白话问题的召回质量。
"""
from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from typing import Any

from .config import Settings

# (口语触发词, 并入查询的法言法语关键词)
QUERY_EXPANSIONS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("借钱", "借了", "欠钱", "借给", "不还", "赖账", "还钱", "欠条"),
     ("借款合同", "民间借贷", "返还借款", "诉讼时效")),
    (("利息", "高利贷", "利息太高"), ("借款利率", "逾期利息", "利息")),
    (("辞退", "开除", "解雇", "炒鱿鱼", "被裁", "裁员"),
     ("解除劳动合同", "经济补偿", "赔偿金")),
    (("欠薪", "工资", "不发工资", "拖欠", "劳动报酬"), ("劳动报酬", "工资", "拖欠劳动报酬")),
    (("押金", "房租", "房东", "租房", "退租", "租金"), ("租赁合同", "房屋租赁", "租金")),
    (("假货", "买到假", "假冒", "被骗", "欺诈"), ("欺诈", "消费者", "惩罚性赔偿")),
    (("离婚", "感情破裂", "出轨"), ("离婚", "感情确已破裂")),
    (("家暴", "被打", "殴打"), ("家庭暴力", "人身安全保护令")),
    (("车祸", "被撞", "事故", "受伤"), ("机动车交通事故", "人身损害赔偿", "侵权")),
    (("时效", "过期", "超期", "几年了"), ("诉讼时效", "诉讼时效期间", "三年")),
    (("合同", "违约", "毁约", "违约了"), ("违约责任", "合同")),
    (("继承", "遗产", "遗嘱", "去世"), ("继承", "遗产", "遗嘱")),
    (("物业", "小区"), ("物业服务合同",)),
    (("定金", "订金", "预付款"), ("定金",)),
    (("退货", "退款", "七天无理由"), ("消费者权益保护", "退货")),
]


def expansion_for(query: str) -> list[str]:
    """根据口语触发词返回应并入查询的法言法语关键词。"""
    hits: list[str] = []
    for triggers, keywords in QUERY_EXPANSIONS:
        if any(t in query for t in triggers):
            hits.extend(keywords)
    return hits


def _format_block_from(articles: list[dict]) -> str:
    """与 skill 的 format_block 输出格式保持一致。"""
    if not articles:
        return ""
    lines = ["【参考法条（离线库预检索，供引用；引用时务必核对条号与原文）】"]
    for a in articles:
        t = a["text"].strip()
        if len(t) > 240:
            t = t[:240] + "……"
        if not t:
            t = "（详见《%s》第%s条原文）" % (a["law"], a["num"])
        lines.append("- 《%s》第%s条：%s" % (a["law"], a["num"], t))
    return "\n".join(lines)


class StatuteService:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._index: Any | None = None
        self._lock = threading.Lock()

    def _load_index(self) -> Any:
        script = (
            self._settings.skill_root
            / "references"
            / "20-statute-lookup"
            / "lookup_statute.py"
        )
        if not script.exists():
            raise FileNotFoundError(f"缺少法条检索脚本:{script}")
        spec = importlib.util.spec_from_file_location("_legal_selfhelp_lookup", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.StatuteIndex()

    def index(self) -> Any:
        with self._lock:
            if self._index is None:
                self._index = self._load_index()
            return self._index

    @property
    def ready(self) -> bool:
        with self._lock:
            return self._index is not None

    @property
    def article_count(self) -> int:
        with self._lock:
            return len(self._index.articles) if self._index is not None else 0

    def search_expanded(self, query: str, top_k: int | None = None) -> list[dict]:
        """把口语关键词并入查询串后检索,让打分同时命中法律原文措辞。"""
        top_k = top_k or self._settings.statute_top_k
        combined = query
        if self._settings.statute_expand:
            keywords = expansion_for(query)
            if keywords:
                combined = query + " " + " ".join(keywords)
        return self.index().search(combined, top_k=top_k)

    def block(self, query: str, top_k: int | None = None) -> str:
        return _format_block_from(self.search_expanded(query, top_k=top_k))

    def search(self, query: str, top_k: int | None = None) -> list[dict]:
        return self.search_expanded(query, top_k=top_k)