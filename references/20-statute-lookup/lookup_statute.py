#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lookup_statute.py —— legal-selfhelp 内置法条检索工具（离线优先，可在线增强）

这是 skill / agent 的"查法条"核心能力，随包发布、不依赖任何付费连接器。
用法（供模型/agent 调用）:
  python lookup_statute.py --query "诉讼时效 三年" [--top 8] [--json]
  python lookup_statute.py --law "民法典" --article "188" [--json]

检索优先级（与 SKILL.md Rule 5 / Rule 14 完全一致）:
  1. 在线增强（可选，需用户本机网络可达 flk.npc.gov.cn）：若指定具体法规且命中内置
     "高频法规 bbbs 映射"，调用 C18 抓取器抓该法规逐字官方原文；
  2. 离线检索（永远可用，无网也行）：C15 实体法条库 / C16 民法典 7 编 / C17 司法解释索引；
  3. 都无命中：返回空结果，调用方应将该条文标 [待核验]，严禁编造。

输出：默认人类可读文本；--json 时输出 JSON 数组（便于 agent 解析后引用）。

实现说明：
  - 仅用 Python 标准库（os / re / json / argparse / subprocess），保证在干净机器可跑；
  - 离线检索用正则遍历目标文件，按"多关键词 AND"匹配，返回命中行 + 前后各 1 行上下文；
  - 不载入整部《民法典》到内存，按需逐文件读取，避免占用上下文。
"""

import argparse
import json
import os
import re
import subprocess
import sys

# ---- 定位 skill 根目录（脚本在 references/20-statute-lookup/ 下） ----
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---- 离线检索目标 ----
OFFLINE_TARGETS = [
    os.path.join(SKILL_ROOT, "references", "15-entity-law-library.md"),
    os.path.join(SKILL_ROOT, "references", "16-civil-code"),
    os.path.join(SKILL_ROOT, "references", "17-civil-interpretations"),
]

# ---- 民法典 7 编 -> 文件名映射（用于按条号精确定位） ----
CIVIL_CODE_FILES = {
    "总则": "总则.md",
    "物权": "物权.md",
    "合同": "合同.md",
    "人格权": "人格权.md",
    "婚姻家庭": "婚姻家庭.md",
    "继承": "继承.md",
    "侵权责任": "侵权责任.md",
    "附则": "附则.md",
}

# ---- 高频法规 bbbs 映射（预留在线增强；留空时仅做离线检索） ----
# 形如 "法规名": "bbbs标识"。由用户本机运行 C18 抓取时按需补全。
HIGH_FREQ_BBBS = {
    # "民事诉讼法": "xxxxxxxxxxxxxxxxxxxx",
}

C18_SCRIPT = os.path.join(SKILL_ROOT, "references", "18-legal-scraper", "npc_law_raw_desktop.py")


def iter_offline_files():
    """生成所有离线检索目标文件（含子目录）。"""
    for t in OFFLINE_TARGETS:
        if os.path.isfile(t):
            yield t
        elif os.path.isdir(t):
            for root, _dirs, files in os.walk(t):
                for f in files:
                    if f.endswith(".md"):
                        yield os.path.join(root, f)


def search_offline(query, top=8):
    """在离线库里按多关键词 AND 检索，返回命中片段列表。"""
    keywords = [k.strip() for k in re.split(r"[\s,，、]+", query) if k.strip()]
    if not keywords:
        return []
    results = []
    seen = set()
    for path in iter_offline_files():
        try:
            with open(path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(lines):
            low = line.lower()
            if all(k.lower() in low for k in keywords):
                key = (path, i)
                if key in seen:
                    continue
                seen.add(key)
                ctx_before = lines[i - 1].strip() if i > 0 else ""
                ctx_after = lines[i + 1].strip() if i + 1 < len(lines) else ""
                results.append({
                    "source": os.path.relpath(path, SKILL_ROOT),
                    "line": i + 1,
                    "before": ctx_before,
                    "hit": line.strip(),
                    "after": ctx_after,
                })
                if len(results) >= top:
                    return results
    return results


def num_to_cn(num):
    """阿拉伯数字 -> 中文数字（支持到 99999，用于民法典汉字条号检索）。"""
    if isinstance(num, str):
        if num.isdigit():
            num = int(num)
        else:
            return num
    digits = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九"]

    def _below_wan(n):
        res = ""
        if n >= 1000:
            res += digits[n // 1000] + "千"; n %= 1000
        if n >= 100:
            res += digits[n // 100] + "百"; n %= 100
        if n >= 10:
            if n // 10 == 1 and n % 10 == 0:
                res += "十"
            else:
                res += digits[n // 10] + "十"
            n %= 10
        if n > 0:
            res += digits[n]
        return res

    if num == 0:
        return "零"
    if num < 10000:
        return _below_wan(num)
    wan = num // 10000
    mod = num % 10000
    return _below_wan(wan) + "万" + (_below_wan(mod) if mod else "")


def lookup_article(law, article, top=4):
    """按法规名+条号精确定位（优先民法典各编）。"""
    results = []
    if "民法典" in law or "民法" in law:
        # 同时支持阿拉伯数字(188)与中文数字(一百八十八)条号
        cn_article = num_to_cn(article) if str(article).isdigit() else article
        article_pat = r"第\s*(?:%s|%s)\s*条" % (re.escape(str(article)), re.escape(cn_article))
        # 逐编检索第 X 条
        for _branch, fname in CIVIL_CODE_FILES.items():
            fpath = os.path.join(SKILL_ROOT, "references", "16-civil-code", fname)
            if not os.path.isfile(fpath):
                continue
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    lines = fh.readlines()
            except (OSError, UnicodeDecodeError):
                continue
            pat = re.compile(article_pat)
            for i, line in enumerate(lines):
                if pat.search(line):
                    ctx_before = lines[i - 1].strip() if i > 0 else ""
                    ctx_after = lines[i + 1].strip() if i + 1 < len(lines) else ""
                    results.append({
                        "source": os.path.relpath(fpath, SKILL_ROOT),
                        "line": i + 1,
                        "before": ctx_before,
                        "hit": line.strip(),
                        "after": ctx_after,
                    })
                    if len(results) >= top:
                        return results
    # 退而在全部离线库搜 "《law》第X条"
    if not results:
        q = "%s 第%s条" % (law, article)
        results = search_offline(q, top=top)
    return results


def try_online(law):
    """预留在线增强：若命中 bbbs 映射且 C18 脚本可用，抓在线逐字原文。"""
    bbbs = HIGH_FREQ_BBBS.get(law.strip())
    if not bbbs:
        return None
    if not os.path.isfile(C18_SCRIPT):
        return None
    try:
        out_dir = os.path.join(SKILL_ROOT, "references", "20-statute-lookup", "_online_cache")
        os.makedirs(out_dir, exist_ok=True)
        proc = subprocess.run(
            [sys.executable, C18_SCRIPT, "--bbbs", bbbs, "--output-dir", out_dir],
            capture_output=True, text=True, timeout=90,
        )
        if proc.returncode == 0:
            return {"source": "online:C18(%s)" % law, "note": "已调用 C18 抓取，请读取 _online_cache 目录引用原文"}
    except Exception:
        return None
    return None


def render_human(records, query_desc):
    if not records:
        return "（未检索到匹配条文，请标 [待核验] 或改用其他关键词）"
    out = ["【法条检索结果】%s" % query_desc, "-" * 40]
    for r in records:
        if r.get("before"):
            out.append("  …%s" % r["before"])
        out.append("  ▶ [%s#L%s] %s" % (r["source"], r.get("line", "?"), r["hit"]))
        if r.get("after"):
            out.append("  …%s" % r["after"])
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="legal-selfhelp 法条检索工具（离线优先）")
    ap.add_argument("--query", help="关键词检索（多词以空格分隔，按 AND 匹配）")
    ap.add_argument("--law", help="具体法规名（配合 --article 精确定位）")
    ap.add_argument("--article", help="条号，如 188")
    ap.add_argument("--top", type=int, default=8, help="最多返回条数")
    ap.add_argument("--json", action="store_true", help="以 JSON 数组输出（便于 agent 解析）")
    args = ap.parse_args()

    records = []
    desc = ""
    if args.law and args.article:
        desc = "《%s》第%s条" % (args.law, args.article)
        records = lookup_article(args.law, args.article, top=args.top)
        # 在线增强（仅当离线未命中且命中 bbbs 映射）
        if not records:
            online = try_online(args.law)
            if online:
                records = [online]
    elif args.query:
        desc = "关键词：%s" % args.query
        records = search_offline(args.query, top=args.top)
    else:
        ap.print_help()
        return 1

    if args.json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        print(render_human(records, desc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
