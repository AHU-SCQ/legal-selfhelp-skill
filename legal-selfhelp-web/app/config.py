"""应用配置:环境变量 + .env 文件(极简解析,不依赖 python-dotenv)。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    """读取 KEY=VALUE 形式的 .env,已存在的环境变量优先。"""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv(PROJECT_ROOT / ".env")


def _find_skill_root() -> Path:
    """定位 skill 根目录(必须包含 SKILL.md 与 references/)。"""
    env = os.environ.get("SKILL_ROOT")
    if env:
        p = Path(env).resolve()
        if (p / "SKILL.md").exists() and (p / "references").is_dir():
            return p
    candidates = [
        PROJECT_ROOT / "skill",
        PROJECT_ROOT.parent / "legal-selfhelp-repo",
    ]
    for c in candidates:
        if (c / "SKILL.md").exists() and (c / "references").is_dir():
            return c.resolve()
    for parent in PROJECT_ROOT.parents:
        if (parent / "SKILL.md").exists() and (parent / "references").is_dir():
            return parent
    raise FileNotFoundError(
        "未找到 skill 根目录(需包含 SKILL.md 与 references/)。"
        "可设置环境变量 SKILL_ROOT 指向 skill 所在目录。"
    )


def _env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    skill_root: Path = field(default_factory=_find_skill_root)
    llm_provider: str = os.environ.get("LLM_PROVIDER", "deepseek")
    llm_base_url: str = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    llm_api_key: str = os.environ.get("LLM_API_KEY", "")
    llm_model: str = os.environ.get("LLM_MODEL", "deepseek-chat")
    temperature: float = float(os.environ.get("LLM_TEMPERATURE", "0.3"))
    statute_top_k: int = int(os.environ.get("STATUTE_TOP_K", "18"))
    statute_expand: bool = _env_bool("STATUTE_EXPAND", True)
    max_history_messages: int = int(os.environ.get("MAX_HISTORY_MESSAGES", "24"))
    host: str = os.environ.get("HOST", "0.0.0.0")
    port: int = int(os.environ.get("PORT", "8000"))

    @property
    def is_mock(self) -> bool:
        return self.llm_provider.lower() == "mock" or self.llm_base_url.lower() == "mock"