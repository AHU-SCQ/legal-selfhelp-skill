"""证据整理服务:上传管理 + 律师式审查整理 + 证据目录(Word) + 打包下载(ZIP)。"""
from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

from .config import PROJECT_ROOT, Settings
from .llm import LLMError, complete

EVIDENCE_ROOT = PROJECT_ROOT / "data" / "evidence"
MAX_FILE_MB = 30
MAX_FILES = 30
ALLOWED_EXT = {
    ".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".ofd",
    ".mp3", ".m4a", ".wav", ".aac", ".amr", ".flac",
    ".zip", ".rar", ".7z",
}
CATEGORY_HINT = {
    ".pdf": "文档", ".doc": "文档", ".docx": "文档", ".txt": "文档", ".csv": "文档", ".ofd": "文档",
    ".jpg": "图片", ".jpeg": "图片", ".png": "图片", ".webp": "图片", ".bmp": "图片", ".gif": "图片",
    ".xls": "表格", ".xlsx": "表格",
    ".mp3": "录音", ".m4a": "录音", ".wav": "录音", ".aac": "录音", ".amr": "录音", ".flac": "录音",
    ".zip": "压缩包", ".rar": "压缩包", ".7z": "压缩包",
    ".ppt": "演示", ".pptx": "演示",
}


def _session_dir(session_id: str) -> Path:
    safe = re.sub(r"[^0-9A-Za-z_-]", "", session_id or "")[:64] or "default"
    d = EVIDENCE_ROOT / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    base = Path(name or "").name.strip()
    base = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", base)
    base = re.sub(r"\s+", " ", base).strip()
    return base[:120] or "未命名文件"


def _ext(name: str) -> str:
    return Path(name).suffix.lower()


# ---------- 上传管理 ----------

def save_upload(session_id: str, filename: str, data: bytes) -> dict:
    if len(data) > MAX_FILE_MB * 1024 * 1024:
        raise ValueError(f"文件超过 {MAX_FILE_MB}MB 上限")
    ext = _ext(filename)
    if ext not in ALLOWED_EXT:
        allowed = "、".join(sorted(ALLOWED_EXT))
        raise ValueError(f"不支持 {ext or '无扩展名'} 格式，支持：{allowed}")
    if len(list_files(session_id)) >= MAX_FILES:
        raise ValueError(f"证据文件最多 {MAX_FILES} 个")
    d = _session_dir(session_id)
    name = _safe_name(filename)
    target = d / name
    if target.exists():
        target = d / f"{target.stem}({datetime.now().strftime('%H%M%S')}){target.suffix}"
    target.write_bytes(data)
    return {"name": target.name, "size": len(data), "kind": CATEGORY_HINT.get(ext, "其他")}


def list_files(session_id: str) -> list[dict]:
    d = _session_dir(session_id)
    out = []
    for p in sorted(d.iterdir(), key=lambda x: x.name.lower()):
        if p.is_file() and p.suffix.lower() not in (".json", ".zip"):
            out.append({
                "name": p.name,
                "size": p.stat().st_size,
                "ext": p.suffix.lower(),
                "kind": CATEGORY_HINT.get(p.suffix.lower(), "其他"),
            })
    return out


def delete_file(session_id: str, filename: str) -> None:
    d = _session_dir(session_id).resolve()
    target = (d / _safe_name(filename)).resolve()
    if not str(target).startswith(str(d)):
        raise ValueError("非法文件名")
    if target.is_file():
        target.unlink()


# ---------- 律师式整理(LLM) ----------

def _build_prompt(case_context: str, files: list[dict]) -> list[dict]:
    fl = "\n".join(f"- {f['name']}（{f['kind']}，约{f['size'] // 1024}KB）" for f in files)
    sys = (
        "你是执业律师的证据审查助手，正在帮一位完全不懂法律的当事人整理诉讼证据。"
        "你要像资深律师审查证据一样工作：按证据种类分类、编号、写明每份证据的来源与证明目的、"
        "指出还缺什么关键证据、指出证据瑕疵并给出补救办法。\n\n"
        "输出要求：只输出一个 JSON 对象，不要输出任何其他文字、注释或 Markdown。JSON 结构如下：\n"
        "{\n"
        '  "case_type": "初步判断的案由，一句话",\n'
        '  "summary": "总体评价：证据是否成链、缺口多大，一段话，用大白话",\n'
        '  "entries": [\n'
        '    { "no": 1, "name": "证据名称", "category": "证据种类（书证/物证/视听资料/电子数据/证人证言/鉴定意见/勘验笔录）",'
        ' "source": "来源（谁提供、从哪来）", "purpose": "证明目的（想证明什么事实，具体到本案，一句话）",'
        ' "format": "提交形式（原件/复印件/打印件/截图/光盘）", "status": "可用/需补强/待确认" }\n'
        "  ],\n"
        '  "missing": [ { "item": "缺什么证据", "why": "为什么需要（对应哪个构成要件）", "how": "怎么获取" } ],\n'
        '  "issues": [ { "file": "涉及哪个文件", "problem": "问题/瑕疵", "fix": "补救办法" } ]\n'
        "}\n"
        "硬性要求：\n"
        "1. entries 必须为上传的每份文件至少生成一条，文件多就多条；同名不同文件分开编号。\n"
        "2. missing 按重要性从高到低排序；确实不缺就写空数组。\n"
        "3. issues 针对电子证据等给出固定化建议（如微信记录完整截图/公证、录音转文字稿），没有就写空数组。\n"
        "4. 证明目的要结合案件背景写具体，不要泛泛而谈。\n"
        "5. 用词通俗，让不懂法律的当事人能看懂。"
    )
    user = (
        f"案件背景（当事人自述，仅作参考）：\n{case_context or '（未提供，请根据证据文件名称推断可能案情）'}\n\n"
        f"当事人上传的证据文件清单：\n{fl}"
    )
    return [{"role": "system", "content": sys}, {"role": "user", "content": user}]


def _parse_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"证据整理结果解析失败（{e}），请重试") from e


def _mock_organize(files: list[dict], case_context: str) -> dict:
    entries = [
        {
            "no": i,
            "name": f["name"],
            "category": "电子数据" if f["kind"] == "录音" else ("书证" if f["kind"] == "文档" else "其他"),
            "source": "当事人提交",
            "purpose": f"证明案件相关事实（{f['name']}）",
            "format": "原件/打印件",
            "status": "待确认",
        }
        for i, f in enumerate(files, 1)
    ]
    return {
        "case_type": "（mock 模式未识别）",
        "summary": "当前是 mock 演示模式，未调用真实模型。配置 LLM_API_KEY 后即可获得律师式证据整理。",
        "entries": entries,
        "missing": [],
        "issues": [],
        "files": files,
        "organized_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


async def organize(settings: Settings, session_id: str, case_context: str) -> dict:
    files = list_files(session_id)
    if not files:
        raise ValueError("请先上传证据文件")
    if settings.is_mock:
        result = _mock_organize(files, case_context)
    else:
        messages = _build_prompt(case_context, files)
        raw = await complete(settings, messages, json_mode=True)
        result = _parse_json(raw)
        for key in ("entries", "missing", "issues"):
            if not isinstance(result.get(key), list):
                result[key] = []
        for i, e in enumerate(result.get("entries", []), 1):
            e["no"] = i
    result["files"] = files
    result["organized_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    d = _session_dir(session_id)
    (d / "organized.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


def load_organized(session_id: str) -> dict | None:
    p = _session_dir(session_id) / "organized.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
    return None


# ---------- 证据目录 Word ----------

def _write_docx(path: Path, title: str, headers: list[str], rows: list[list[str]]) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "SimSun"
    normal.font.size = Pt(10.5)
    h = doc.add_heading(title, level=0)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for j, htext in enumerate(headers):
        cell = table.rows[0].cells[j]
        cell.text = str(htext)
        for p in cell.paragraphs:
            for r in p.runs:
                r.font.bold = True
    for row in rows:
        cells = table.add_row().cells
        for j, val in enumerate(row):
            cells[j].text = str(val)
    doc.save(path)


def _write_note_txt(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_package(session_id: str) -> Path:
    """按律师归档方式打包:证据目录.docx + 还缺什么.docx + 瑕疵补救.docx + 整理说明.txt + 原始证据/。"""
    d = _session_dir(session_id)
    organized = load_organized(session_id)
    if not organized:
        raise ValueError("请先整理证据，再打包下载")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_path = d / f"证据整理包_{stamp}.zip"

    entries = organized.get("entries", [])
    missing = organized.get("missing", [])
    issues = organized.get("issues", [])
    files = organized.get("files", [])

    _write_docx(
        d / "_目录.docx",
        "证据目录",
        ["序号", "证据名称", "证据种类", "来源", "证明目的", "提交形式", "状态"],
        [
            [
                str(e.get("no", i)),
                e.get("name", ""),
                e.get("category", ""),
                e.get("source", ""),
                e.get("purpose", ""),
                e.get("format", ""),
                e.get("status", ""),
            ]
            for i, e in enumerate(entries, 1)
        ],
    )
    _write_docx(
        d / "_还缺什么.docx",
        "还缺什么（补充证据指引）",
        ["缺什么", "为什么需要", "怎么获取"],
        [[m.get("item", ""), m.get("why", ""), m.get("how", "")] for m in missing],
    )
    if issues:
        _write_docx(
            d / "_瑕疵.docx",
            "证据瑕疵与补救",
            ["涉及文件", "问题/瑕疵", "补救办法"],
            [[m.get("file", ""), m.get("problem", ""), m.get("fix", "")] for m in issues],
        )
    _write_note_txt(
        d / "_说明.txt",
        [
            "证据整理说明",
            "整理时间：" + str(organized.get("organized_at", "")),
            "案由判断：" + str(organized.get("case_type", "")),
            "",
            "总体评价：" + str(organized.get("summary", "")),
            "",
            "使用提示：证据目录中的『证明目的』可结合开庭时法官问话微调；",
            "『还缺什么』清单建议在立案前尽量补齐；电子证据请保留原始载体（手机/电脑）。",
            "本整理仅供当事人参考，不构成正式法律意见。",
        ],
    )

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(d / "_目录.docx", "证据目录.docx")
        zf.write(d / "_还缺什么.docx", "还缺什么-补充证据指引.docx")
        if (d / "_瑕疵.docx").exists():
            zf.write(d / "_瑕疵.docx", "证据瑕疵与补救.docx")
        zf.write(d / "_说明.txt", "整理说明.txt")
        for i, f in enumerate(files, 1):
            src = d / f["name"]
            if src.is_file():
                zf.write(src, f"原始证据/{i:02d}_{f['name']}")

    for tmp in d.glob("_*.docx"):
        tmp.unlink()
    (d / "_说明.txt").unlink(missing_ok=True)
    return zip_path