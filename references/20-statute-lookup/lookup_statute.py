#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lookup_statute.py —— legal-selfhelp 内置法条检索工具（离线优先，可在线增强）

这是 skill / agent 的"查法条"核心能力，随包发布、不依赖任何付费连接器。

检索优先级（与 SKILL.md 规则一致）：
  1. 在线增强（可选）：若指定具体法规且命中内置映射，调用 C18 抓取器抓逐字官方原文；
  2. 离线检索（永远可用，无网也行）：C15 实体法条库 / C16 民法典 7 编 / C17 司法解释 /
     C21 刑法 / C22 知识产权 / C23 公司法与商法 / C24 劳动法 / C25 涉外法；
  3. 都无命中：返回空结果，调用方应将该条文标 [待核验]，严禁编造。

本工具同时是「法条自动预检索注入（RAG）」的检索后端：
  - 普通查询：python lookup_statute.py --query "关键词"
  - 生成注入块（供模型/宿主直接作为【法条依据】底座）：python lookup_statute.py --query "关键词" --block
  - 精确条号：python lookup_statute.py --law 刑法 --article 20
  - 机器可读：追加 --json

实现说明：
  - 纯 Python 标准库（os / re / json / argparse / subprocess / math），干净机器可跑；
  - 离线检索用「字符 bigram + IDF 加权」做语义相关度排序，比简单关键词计数更准，
    能把「借款合同 / 逾期利息」这类查询正确召回《民法典》第 577/584/679 条等；
  - 解析为「法规名 + 条号 + 条文」结构化条目，覆盖 C15/C16/C17/C21-C25 全部离线库。
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys

# ---- 定位 skill 根目录（脚本在 references/20-statute-lookup/ 下） ----
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---- 离线检索目标（覆盖全部内置法条库） ----
OFFLINE_TARGETS = [
    os.path.join(SKILL_ROOT, "references", "15-entity-law-library.md"),
    os.path.join(SKILL_ROOT, "references", "16-civil-code"),
    os.path.join(SKILL_ROOT, "references", "17-civil-interpretations"),
    os.path.join(SKILL_ROOT, "references", "C21-刑法核心条文.md"),
    os.path.join(SKILL_ROOT, "references", "C22-知识产权法核心条文.md"),
    os.path.join(SKILL_ROOT, "references", "C23-公司法与商法核心条文.md"),
    os.path.join(SKILL_ROOT, "references", "C24-劳动与社会保障法核心条文.md"),
    os.path.join(SKILL_ROOT, "references", "C25-涉外与跨国民商事法律核心条文.md"),
]

# ---- 民法典 7 编 -> 文件名映射 ----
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
HIGH_FREQ_BBBS = {}

C18_SCRIPT = os.path.join(SKILL_ROOT, "references", "18-legal-scraper", "npc_law_raw_desktop.py")

_ART_RE = re.compile(r"^第[一二三四五六七八九十百千万零两\d]+条")
_HEAD_RE = re.compile(r"^(第[一二三四五六七八九十百千万零两\d]+编|第[一二三四五六七八九十百千万零两\d]+章|第[一二三四五六七八九十百千万零两\d]+节|第[一二三四五六七八九十百千万零两\d]+分编)")
_CORE_LAW_RE = re.compile(r"##\s*.*?《([^》]+)》")
_CORE_ART_RE = re.compile(r"^[-\*]\s*\*\*第([一二三四五六七八九十百千万零两\d]+)条\*\*\s*（[^）]*）\s*[：:]?\s*(.*)$")


def _to_arabic(s):
    s = s.strip()
    if s.isdigit():
        return int(s)
    table = {'零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5,
             '六': 6, '七': 7, '八': 8, '九': 9, '十': 10, '百': 100, '千': 1000, '万': 10000}
    total = 0
    section = 0
    for ch in s:
        if ch in table:
            val = table[ch]
            if val in (10, 100, 1000, 10000):
                total += (section if section > 0 else 1) * val
                section = 0
            else:
                section = val
    return total + section


def _bigrams(text):
    text = re.sub(r"\s+", "", text)
    return set(text[i:i + 2] for i in range(len(text) - 1))


def _parse_civil_md(path):
    out = []
    law = "中华人民共和国民法典"
    cur = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            m = _ART_RE.match(line.strip())
            if m:
                head = m.group(0)
                rest = line.strip()[len(head):].strip()
                cur = {"law": law, "num": _to_arabic(head[1:-1]), "text": rest}
                out.append(cur)
            elif cur is not None and line.strip():
                cur["text"] += line.strip()
    return out


def _norm_law(law):
    """归一化法律名，避免「民法典」与「中华人民共和国民法典」被视为两条。"""
    law = (law or "").strip()
    if law in ("民法典",):
        return "中华人民共和国民法典"
    return law


def _parse_entity_md(path):
    out = []
    cur = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            m = re.match(r"^###\s*《([^》]+)》\s*第([一二三四五六七八九十百千万零两\d]+)条", line)
            if m:
                cur = {"law": _norm_law(m.group(1)), "num": _to_arabic(m.group(2)), "text": ""}
                out.append(cur)
            elif cur is not None and line.strip() and not line.startswith("#"):
                cur["text"] += line.strip()
    return out


def _parse_interp_md(path):
    out = []
    law = os.path.splitext(os.path.basename(path))[0]
    cur = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            m = _ART_RE.match(line.strip())
            if m:
                head = m.group(0)
                rest = line.strip()[len(head):].strip()
                cur = {"law": law, "num": _to_arabic(head[1:-1]), "text": rest}
                out.append(cur)
            elif cur is not None and line.strip() and not _HEAD_RE.match(line.strip()):
                cur["text"] += line.strip()
    return out


def _parse_core_md(path):
    """解析 C21-C25 核心条文库：'- **第X条**（名称）：文本'，法律名取自 '## 《法律名》' 标题。"""
    out = []
    fname = os.path.basename(path)
    cur_law = "中华人民共和国刑法" if fname.startswith("C21") else None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            s = line.strip()
            mh = _CORE_LAW_RE.search(s)
            if mh and s.startswith("##"):
                cur_law = mh.group(1)
                continue
            ma = _CORE_ART_RE.match(s)
            if ma:
                num = _to_arabic(ma.group(1))
                text = ma.group(2).strip()
                law = cur_law or "?"
                out.append({"law": law, "num": num, "text": text})
    return out


class StatuteIndex:
    """离线法条结构化索引 + IDF 加权检索（RAG 后端）。"""

    def __init__(self, ref_root=None):
        self.articles = []
        self._indexed = False
        self.ref_root = ref_root or self._find_root()
        self._build()

    def _find_root(self):
        for t in OFFLINE_TARGETS:
            if os.path.isfile(t) or os.path.isdir(t):
                return SKILL_ROOT
        return None

    def _build(self):
        if self._indexed or not self.ref_root:
            return
        root = os.path.join(self.ref_root, "references")
        cc = os.path.join(root, "16-civil-code")
        if os.path.isdir(cc):
            for fn in os.listdir(cc):
                if fn in ("_目录.md", "16-manifest.md") or not fn.endswith(".md"):
                    continue
                self.articles.extend(_parse_civil_md(os.path.join(cc, fn)))
        ci = os.path.join(root, "17-civil-interpretations")
        if os.path.isdir(ci):
            for fn in os.listdir(ci):
                if fn.endswith(".md"):
                    self.articles.extend(_parse_interp_md(os.path.join(ci, fn)))
        c15 = os.path.join(root, "15-entity-law-library.md")
        if os.path.isfile(c15):
            self.articles.extend(_parse_entity_md(c15))
        for tag in ["C21-刑法核心条文.md", "C22-知识产权法核心条文.md",
                    "C23-公司法与商法核心条文.md", "C24-劳动与社会保障法核心条文.md",
                    "C25-涉外与跨国民商事法律核心条文.md"]:
            p = os.path.join(root, tag)
            if os.path.isfile(p):
                self.articles.extend(_parse_core_md(p))
        # 去重（同名同条保留更长文本）
        seen = {}
        for a in self.articles:
            key = (a["law"], a["num"])
            if key not in seen or len(a["text"]) > len(seen[key]["text"]):
                seen[key] = a
        self.articles = list(seen.values())
        for a in self.articles:
            a["_bg"] = _bigrams(a["law"] + a["text"])
        n = len(self.articles)
        df = {}
        for a in self.articles:
            for bg in a["_bg"]:
                df[bg] = df.get(bg, 0) + 1
        self._idf = {bg: math.log((n + 1) / (c + 0.5)) for bg, c in df.items()}
        self._indexed = True

    def search(self, query, top_k=18, min_score=2.0):
        q = _bigrams(query)
        if not q:
            return []
        scored = []
        for a in self.articles:
            sc = 0.0
            for bg in (q & a["_bg"]):
                sc += self._idf.get(bg, 0.0)
            if sc >= min_score:
                scored.append((sc, a))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [a for _, a in scored[:top_k]]

    def lookup(self, law, article):
        """按法规名（子串匹配）+ 条号精确定位。"""
        try:
            num = int(article)
        except (TypeError, ValueError):
            num = _to_arabic(str(article))
        law = (law or "").replace(" ", "")
        out = []
        for a in self.articles:
            if a["num"] == num and law in a["law"].replace(" ", ""):
                out.append(a)
        # 退而求其次：仅按条号匹配（当法律名很模糊时）
        if not out:
            for a in self.articles:
                if a["num"] == num:
                    out.append(a)
        return out

    def format_block(self, query, top_k=18):
        arts = self.search(query, top_k=top_k)
        if not arts:
            return ""
        lines = ["【参考法条（离线库预检索，供引用；引用时务必核对条号与原文）】"]
        for a in arts:
            t = a["text"].strip()
            if len(t) > 240:
                t = t[:240] + "……"
            if not t:
                t = "（详见《%s》第%s条原文）" % (a["law"], a["num"])
            lines.append("- 《%s》第%s条：%s" % (a["law"], a["num"], t))
        return "\n".join(lines)


def render_human(records):
    if not records:
        return "（未检索到匹配条文，请标 [待核验] 或改用其他关键词）"
    out = ["【法条检索结果】", "-" * 40]
    for r in records:
        out.append("  ▶ 《%s》第%s条：%s" % (r.get("law"), r.get("num"), r.get("text", "")[:300]))
        out.append("")
    return "\n".join(out)


def try_online(law):
    bbbs = HIGH_FREQ_BBBS.get(law.strip())
    if not bbbs or not os.path.isfile(C18_SCRIPT):
        return None
    try:
        out_dir = os.path.join(SKILL_ROOT, "references", "20-statute-lookup", "_online_cache")
        os.makedirs(out_dir, exist_ok=True)
        proc = subprocess.run(
            [sys.executable, C18_SCRIPT, "--bbbs", bbbs, "--output-dir", out_dir],
            capture_output=True, text=True, timeout=90,
        )
        if proc.returncode == 0:
            return {"law": law, "note": "已调用 C18 抓取，请读取 _online_cache 目录引用原文"}
    except Exception:
        return None
    return None


def main():
    ap = argparse.ArgumentParser(description="legal-selfhelp 法条检索工具（离线优先·IDF 检索）")
    ap.add_argument("--query", help="关键词检索（多词以空格分隔）")
    ap.add_argument("--law", help="具体法规名（配合 --article 精确定位）")
    ap.add_argument("--article", help="条号，如 188 / 20")
    ap.add_argument("--top", type=int, default=18, help="最多返回条数")
    ap.add_argument("--block", action="store_true", help="输出可直接注入的【参考法条】块（RAG 用）")
    ap.add_argument("--json", action="store_true", help="以 JSON 数组输出（便于 agent 解析）")
    args = ap.parse_args()

    records = []
    if args.law and args.article:
        records = StatuteIndex().lookup(args.law, args.article)
        if not records:
            online = try_online(args.law)
            if online:
                records = [online]
    elif args.query:
        idx = StatuteIndex()
        if args.block:
            print(idx.format_block(args.query, top_k=args.top))
            return 0
        records = idx.search(args.query, top_k=args.top)
    else:
        ap.print_help()
        return 1

    if args.json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        print(render_human(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())
