"""读取 skill 本体(SKILL.md),构建系统提示。"""
from __future__ import annotations

from pathlib import Path


def read_skill_md(skill_root: Path) -> str:
    path = skill_root / "SKILL.md"
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        idx = text.find("---", 3)
        if idx != -1:
            text = text[idx + 3:]
    return text.strip()


def build_system_prompt(skill_root: Path, statute_block: str) -> str:
    """系统提示 = SKILL.md 主逻辑 + 离线库预检索的法条块。"""
    system = read_skill_md(skill_root)
    if statute_block:
        system += "\n\n" + statute_block
        system += (
            "\n（上方【参考法条】为离线库预检索结果，请优先依据其中条文作答；"
            "引用务必核对条号与原文；库内未覆盖的法条标 [待核验]。）"
        )
    return system