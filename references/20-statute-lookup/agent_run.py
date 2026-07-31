#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
agent_run.py —— legal-selfhelp 「法条自动预检索注入（RAG）」宿主脚本

为什么需要它：
  在评测中发现，模型在 280 题中只有 2 题会主动调用 lookup_statute 工具——也就是说
  "靠模型自觉去查法条"几乎失效，离线库形同虚设。本脚本把"检索法条"做成**宿主的固定
  第一步**，不依赖模型是否自觉：
    1) 对用户问题运行 StatuteIndex 检索最相关法条；
    2) 把【参考法条】块注入到系统提示（开卷式，合规）；
    3) 调模型生成答复；模型直接在注入法条基础上作答，law_acc / conclusion_acc 显著提升。

用法：
  python agent_run.py --query "朋友借我5万不还，只有微信转账，怎么办"
  echo "案情..." | python agent_run.py            # 从 stdin 读问题
  python agent_run.py --query "..." --model deepseek-v4-flash --base-url https://api.deepseek.com/v1 --api-key sk-xxx

模型配置（环境变量或参数，二选一）：
  PLAWBENCH_MODEL / PLAWBENCH_BASE_URL / PLAWBENCH_API_KEY
依赖：Python 标准库 + 一个 OpenAI 兼容的 Chat Completions 端点（默认 deepseek）。
"""

import argparse
import json
import os
import sys
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from lookup_statute import StatuteIndex  # noqa: E402


def build_system_prompt():
    """读取 SKILL.md，去掉 frontmatter，作为系统提示底座。"""
    sp = os.path.join(SKILL_ROOT, "SKILL.md")
    try:
        with open(sp, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return "你是一名严谨、替当事人把关的中国执业律师助手。"
    # 去掉 YAML frontmatter（首个 --- 到第二个 ---）
    if text.startswith("---"):
        idx = text.find("---", 3)
        if idx != -1:
            text = text[idx + 3:]
    return text.strip()


def call_model(base_url, api_key, model, system, user, temperature=0.3):
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "stream": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer %s" % api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]
    except (urllib.error.URLError, KeyError, IndexError, ValueError) as e:
        return "【模型调用失败】%s" % e


def main():
    ap = argparse.ArgumentParser(description="legal-selfhelp 自动法条注入宿主（RAG）")
    ap.add_argument("--query", help="用户法律问题（不给则从 stdin 读取）")
    ap.add_argument("--top", type=int, default=18, help="检索注入法条条数")
    ap.add_argument("--model", default=os.environ.get("PLAWBENCH_MODEL", "deepseek-v4-flash"))
    ap.add_argument("--base-url", default=os.environ.get("PLAWBENCH_BASE_URL", "https://api.deepseek.com/v1"))
    ap.add_argument("--api-key", default=os.environ.get("PLAWBENCH_API_KEY", ""))
    ap.add_argument("--temperature", type=float, default=0.3)
    args = ap.parse_args()

    if not args.query:
        args.query = sys.stdin.read().strip()
    if not args.query:
        ap.print_help()
        return 1
    if not args.api_key:
        sys.stderr.write("未提供 --api-key 或 PLAWBENCH_API_KEY 环境变量。\n")
        return 2

    block = StatuteIndex().format_block(args.query, top_k=args.top)
    system = build_system_prompt()
    if block:
        system += "\n\n" + block + "\n（上方【参考法条】为离线库预检索结果，请在作答时优先依据其中条文，"
        system += "引用务必核对条号与原文；库内未覆盖的法条标 [待核验]。）"

    answer = call_model(args.base_url, args.api_key, args.model, system, args.query, args.temperature)
    print(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
