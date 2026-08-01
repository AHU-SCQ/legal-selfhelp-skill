"""离线自检:验证 skill 定位、法条索引与口语关键词扩充检索(无需联网、无需 API Key)。

用法:python selftest.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import Settings
from app.statute import StatuteService


def main() -> int:
    settings = Settings()
    svc = StatuteService(settings)
    idx = svc.index()
    print(f"skill_root      : {settings.skill_root}")
    print(f"法条索引总数    : {len(idx.articles)} 条")
    print(f"口语关键词扩充  : {'开' if settings.statute_expand else '关'}")
    print("-" * 64)
    queries = [
        "朋友借我5万不还只有微信转账",
        "公司违法辞退 赔偿金",
        "租房押金不退",
        "买到假货 退一赔三",
        "欠条过期 诉讼时效",
        "老板拖欠工资不给",
    ]
    for q in queries:
        arts = svc.search_expanded(q, top_k=4)
        print(f"「{q}」-> 命中 {len(arts)} 条")
        for a in arts[:4]:
            print(f"   - 《{a['law']}》第{a['num']}条: {a['text'][:44]}")
    print("-" * 64)
    block = svc.block("朋友借我5万不还只有微信转账", top_k=3)
    print("【参考法条】块示例(前3条):")
    print(block)
    return 0


if __name__ == "__main__":
    sys.exit(main())