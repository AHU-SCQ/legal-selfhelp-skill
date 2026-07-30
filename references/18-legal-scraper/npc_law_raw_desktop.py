#!/usr/bin/env python3
"""
国家法律法规数据库原始抓取脚本

目标：
1. 仅抓取，不做本地分类。
2. 每部法规保存为一个 Markdown 文件。
3. 所有 Markdown 直接存放在同一个本地文件夹下。
4. 额外生成索引文件和失败清单，便于后续整理。

默认输出目录结构：
桌面/法律法规库/
  中华人民共和国民法典（2021-01-01生效，现行有效）.md
  ...
  _raw_index.json
  _failures.json

说明：
- 使用官网公开接口抓取清单和详情。
- 正文优先下载官方 docx 并提取纯文本。
- 保留题注、目录、正文，不做本地分类。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import unquote, urlencode, urlparse
from xml.etree import ElementTree as ET
from zipfile import ZipFile


BASE_URL = "https://flk.npc.gov.cn"
USER_AGENT = "Mozilla/5.0"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
DEFAULT_OUTPUT_FOLDER_NAME = "法律法规库"

SXX_MAP = {
    1: "已废止",
    2: "已修改",
    3: "现行有效",
    4: "尚未生效",
}

# 严格对齐截图中的五个顶层筛选项，再由官网 codeIdList 展开。
TARGET_SCOPE_CODE_IDS = [
    100,  # 宪法
    101,  # 法律
    201,  # 行政法规
    220,  # 监察法规
    311,  # 司法解释
]


def default_output_dir() -> Path:
    return Path.home() / "Desktop" / DEFAULT_OUTPUT_FOLDER_NAME


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="抓取国家法律法规数据库，并默认保存到当前用户桌面的单一文件夹。"
    )
    parser.add_argument(
        "--output-dir",
        default=str(default_output_dir()),
        help=f"输出目录，默认：~/Desktop/{DEFAULT_OUTPUT_FOLDER_NAME}",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=100,
        help="列表接口分页大小，默认：100",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.1,
        help="请求间隔秒数，默认：0.1",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="仅抓取前 N 部，便于测试",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="同名文件已存在时覆盖写入",
    )
    parser.add_argument(
        "--bbbs",
        default=None,
        help="直接抓取单部法规（按官网 bbbs 标识）。绕过分类枚举，适合 enumData 不可用时定点抓取。",
    )
    parser.add_argument(
        "--scope-code-ids",
        default=None,
        help="逗号分隔的分类码列表，覆盖默认五大类枚举（当 enumData 不可用时手动指定，如 100,101,201,220,311）。",
    )
    return parser.parse_args()


def run_command(cmd: Sequence[str]) -> str:
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            "命令执行失败：\n"
            f"CMD: {' '.join(cmd)}\n"
            f"STDERR: {result.stderr.strip()}"
        )
    return result.stdout


def curl_json(
    path: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    retries: int = 3,
) -> Dict[str, Any]:
    url = path if path.startswith("http") else f"{BASE_URL}{path}"
    if method.upper() == "GET" and payload:
        url = f"{url}?{urlencode(payload, doseq=True)}"

    cmd = ["curl", "-L", "-A", USER_AGENT, url, "-H", "Accept: application/json, text/plain, */*"]
    if method.upper() == "POST":
        cmd.extend(
            [
                "-H",
                "Content-Type: application/json;charset=UTF-8",
                "--data-raw",
                json.dumps(payload or {}, ensure_ascii=False),
            ]
        )

    for attempt in range(1, retries + 1):
        try:
            return json.loads(run_command(cmd).strip())
        except Exception:
            if attempt == retries:
                raise
            time.sleep(0.6 * attempt)
    raise RuntimeError("请求失败")


def curl_download(url: str, dest: Path, retries: int = 3) -> None:
    cmd = ["curl", "-L", "-A", USER_AGENT, url, "-o", str(dest)]
    for attempt in range(1, retries + 1):
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode == 0 and dest.exists() and dest.stat().st_size > 0:
            return
        if attempt == retries:
            raise RuntimeError(f"下载失败：{url}\n{result.stderr.strip()}")
        time.sleep(0.8 * attempt)


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\\\|?*]+', " ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "未命名法规"


def normalize_inline(text: str) -> str:
    text = text.replace("\u3000", " ")
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?([，。；：！？、]) ?", r"\1", text)
    return text.strip()


def canonical(text: str) -> str:
    return re.sub(r"\s+", "", normalize_inline(text))


def flatten_content_titles(content: Optional[Dict[str, Any]]) -> List[str]:
    titles: List[str] = []

    def walk(node: Dict[str, Any]) -> None:
        title = normalize_inline(node.get("title", ""))
        if title:
            titles.append(title)
        for child in node.get("children", []):
            walk(child)

    if content:
        walk(content)
    return titles


def suffix_from_download_url(url: str) -> str:
    path = unquote(urlparse(url).path)
    suffix = Path(path).suffix.lower()
    return suffix or ".docx"


def paragraph_text(node: ET.Element) -> str:
    parts: List[str] = []
    for text_node in node.findall(".//w:t", NS):
        parts.append(text_node.text or "")
    return normalize_inline("".join(parts))


def table_to_lines(node: ET.Element) -> List[str]:
    lines: List[str] = []
    for row in node.findall("./w:tr", NS):
        cells: List[str] = []
        for cell in row.findall("./w:tc", NS):
            cell_texts = [paragraph_text(p) for p in cell.findall(".//w:p", NS)]
            cell_texts = [text for text in cell_texts if text]
            cells.append(" / ".join(cell_texts))
        row_line = " | ".join(cells).strip()
        if row_line:
            lines.append(row_line)
    return lines


def extract_docx_lines(docx_path: Path) -> List[str]:
    with ZipFile(docx_path) as archive:
        xml = archive.read("word/document.xml")
    root = ET.fromstring(xml)
    body = root.find("w:body", NS)
    if body is None:
        return []

    lines: List[str] = []
    for child in body:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = paragraph_text(child)
            if text:
                lines.append(text)
        elif tag == "tbl":
            lines.extend(table_to_lines(child))

    cleaned: List[str] = []
    for line in lines:
        if not line:
            continue
        if re.fullmatch(r"-?\d+-?", line):
            continue
        cleaned.append(line)
    return cleaned


def split_docx_sections(title: str, lines: List[str], toc_titles: List[str]) -> Tuple[List[str], List[str], List[str]]:
    if not lines:
        return [], [], []

    work = list(lines)
    if canonical(work[0]) == canonical(title):
        work = work[1:]

    toc_index = -1
    for idx, line in enumerate(work):
        if canonical(line) == "目录":
            toc_index = idx
            break

    first_heading = None
    for heading in toc_titles:
        if heading in {"题注", "目录", title}:
            continue
        first_heading = heading
        break

    body_start = 0
    if first_heading:
        positions = [idx for idx, line in enumerate(work) if canonical(line) == canonical(first_heading)]
        if toc_index >= 0 and len(positions) >= 2:
            body_start = positions[1]
        elif positions:
            body_start = positions[0]

    preamble: List[str] = []
    toc_lines: List[str] = []
    body_lines: List[str] = work

    if toc_index >= 0:
        preamble = work[:toc_index]
        toc_lines = work[toc_index + 1 : body_start]
        body_lines = work[body_start:]
    elif body_start > 0:
        preamble = work[:body_start]
        body_lines = work[body_start:]

    return preamble, toc_lines, body_lines


def status_label(status_code: Any) -> str:
    if status_code in (None, ""):
        return "未标注"
    try:
        code = int(status_code)
    except (TypeError, ValueError):
        return f"未知状态({status_code})"
    return SXX_MAP.get(code, f"未知状态({status_code})")


def effective_date_label(detail: Dict[str, Any]) -> str:
    sxrq = (detail.get("sxrq") or "").strip()
    gbrq = (detail.get("gbrq") or "").strip()
    if sxrq:
        return f"{sxrq}生效"
    if gbrq:
        return f"{gbrq}公布"
    return "生效日期不详"


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def convert_document_to_docx(source_path: Path, converted_path: Path) -> None:
    run_command(["textutil", "-convert", "docx", str(source_path), "-output", str(converted_path)])


def extract_lines_with_fallback(download_path: Path, temp_dir: Path, stem: str) -> List[str]:
    try:
        return extract_docx_lines(download_path)
    except Exception as first_exc:
        converted_path = temp_dir / f"{stem}.converted.docx"
        try:
            convert_document_to_docx(download_path, converted_path)
            return extract_docx_lines(converted_path)
        except Exception as second_exc:
            raise RuntimeError(
                "正文提取失败："
                f"源文件={download_path.name}; "
                f"首次错误={first_exc}; "
                f"转换后错误={second_exc}"
            ) from second_exc


def markdown_for_raw(
    detail: Dict[str, Any],
    preamble: List[str],
    toc_lines: List[str],
    body_lines: List[str],
    source_scopes: Sequence[str],
) -> str:
    title = detail["title"]
    status = status_label(detail.get("sxx"))
    hierarchy = detail.get("flxz") or "未标注层级"
    lines: List[str] = [
        f"# {title}",
        "",
        f"- 标题：{title}",
        f"- 层级：{hierarchy}",
        f"- 制定机关：{detail.get('zdjgName') or '未知'}",
        f"- 公布日期：{detail.get('gbrq') or '未知'}",
        f"- 生效日期：{detail.get('sxrq') or '未知'}",
        f"- 效力状态：{status}",
        f"- 官网标识：{detail.get('bbbs')}",
        f"- 抓取分类：{'、'.join(source_scopes)}",
        f"- 来源：国家法律法规数据库",
        "",
    ]

    if preamble:
        lines.extend(["## 题注", "", *preamble, ""])

    if toc_lines:
        lines.extend(["## 目录", "", *toc_lines, ""])

    lines.extend(["## 正文", ""])
    lines.extend(body_lines or ["正文提取失败，请回查官方原文文件。"])
    lines.append("")
    return "\n".join(lines)


class RawOnlyCrawler:
    def __init__(
        self,
        output_dir: Path,
        page_size: int,
        sleep_seconds: float,
        overwrite: bool,
        scope_code_ids: Optional[str] = None,
    ) -> None:
        self.output_dir = output_dir
        self.page_size = page_size
        self.sleep_seconds = sleep_seconds
        self.overwrite = overwrite
        self.scope_code_ids_override = scope_code_ids
        self.enum_ok = True
        self.enum_data: Optional[Dict[str, Any]] = None
        try:
            self.enum_data = self.fetch_enum_data()
        except Exception as exc:  # enumData 不可用时降级，不致命
            self.enum_ok = False
            print(f"[警告] 获取分类树 enumData 失败，将走降级路径：{exc}")
        self.scope_values = self.build_scope_values()
        self.index_rows: List[Dict[str, Any]] = []
        self.failed_rows: List[Dict[str, Any]] = []

    def fetch_enum_data(self) -> Dict[str, Any]:
        response = curl_json("/law-search/search/enumData")
        if response.get("code") != 200:
            raise RuntimeError(f"获取 enumData 失败：{response}")
        return response["data"]

    def find_node_by_code(self, code_id: int) -> Optional[Dict[str, Any]]:
        def walk(node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            if node.get("codeId") == code_id:
                return node
            for child in node.get("children", []):
                found = walk(child)
                if found:
                    return found
            return None

        return walk(self.enum_data["flfgfl"])

    def find_node_path_by_code(self, code_id: int) -> List[str]:
        def walk(node: Dict[str, Any], path: List[str]) -> Optional[List[str]]:
            current_name = node.get("name")
            current_path = path + ([current_name] if current_name else [])
            if node.get("codeId") == code_id:
                return current_path
            for child in node.get("children", []):
                found = walk(child, current_path)
                if found:
                    return found
            return None

        return walk(self.enum_data["flfgfl"], []) or []

    def build_scope_values(self) -> List[Tuple[str, List[int]]]:
        # 降级路径 1：手动指定分类码
        if self.scope_code_ids_override:
            codes = [int(x) for x in self.scope_code_ids_override.split(",") if x.strip()]
            return [(f"scope-{c}", [c]) for c in codes]
        # 降级路径 2：enumData 不可用且无覆盖时，直接用顶层五大类码（部分父类可能返回 0 条，
        # 但宪法等叶子类可正常抓取；如需完整覆盖请在可访问 enumData 的网络下运行，或用 --scope-code-ids）
        if not self.enum_ok:
            print("[警告] 未指定 --scope-code-ids 且 enumData 不可用，将仅用顶层分类码试抓（可能不全）。")
            return [(f"scope-{c}", [c]) for c in TARGET_SCOPE_CODE_IDS]
        scopes: List[Tuple[str, List[int]]] = []
        for code_id in TARGET_SCOPE_CODE_IDS:
            node = self.find_node_by_code(code_id)
            if not node:
                raise RuntimeError(f"未在分类树中找到 codeId={code_id}")
            path_names = self.find_node_path_by_code(code_id)
            label = node["name"]
            if len(path_names) >= 2:
                if path_names[-1] == path_names[-2]:
                    label = path_names[-1]
                else:
                    label = "/".join(path_names[-2:])
            scopes.append((label, list(dict.fromkeys(node.get("codeIdList", [])))))
        return scopes

    def fetch_scope_rows(self, values: List[int], limit: Optional[int]) -> List[Dict[str, Any]]:
        page_num = 1
        rows: List[Dict[str, Any]] = []
        total = None
        while True:
            payload = {
                "dataList": [
                    {
                        "fieldName": "flfg_code_id",
                        "values": values,
                        "link": 0,
                        "searchType": 2,
                    }
                ],
                "pageNum": page_num,
                "pageSize": self.page_size,
            }
            response = curl_json("/law-search/highSearch/highSearch", method="POST", payload=payload)
            if response.get("code") != 200:
                raise RuntimeError(f"高级检索失败：{response}")
            total = response.get("total", 0)
            batch = response.get("rows", [])
            rows.extend(batch)
            if limit and len(rows) >= limit:
                return rows[:limit]
            if not batch or len(rows) >= total:
                return rows
            page_num += 1
            time.sleep(self.sleep_seconds)

    def collect_all_rows(self, limit: Optional[int]) -> List[Dict[str, Any]]:
        dedup: Dict[str, Dict[str, Any]] = {}
        for scope_name, values in self.scope_values:
            print(f"[清单] 抓取分类：{scope_name} -> {values}")
            for row in self.fetch_scope_rows(values, limit=limit):
                bbbs = row["bbbs"]
                if bbbs not in dedup:
                    row["_source_scopes"] = [scope_name]
                    dedup[bbbs] = row
                else:
                    dedup[bbbs].setdefault("_source_scopes", []).append(scope_name)
                if limit and len(dedup) >= limit:
                    return list(dedup.values())[:limit]
        return list(dedup.values())

    def fetch_detail(self, bbbs: str) -> Dict[str, Any]:
        response = curl_json("/law-search/search/flfgDetails", method="GET", payload={"bbbs": bbbs})
        if response.get("code") != 200:
            raise RuntimeError(f"获取详情失败：bbbs={bbbs}, response={response}")
        return response["data"]

    def fetch_download_url(self, bbbs: str, fmt: str = "docx") -> Optional[str]:
        response = curl_json("/law-search/download/pc", method="GET", payload={"bbbs": bbbs, "format": fmt})
        if response.get("code") != 200:
            return None
        data = response.get("data") or {}
        return data.get("url")

    def build_markdown(self, detail: Dict[str, Any], source_scopes: Sequence[str], temp_dir: Path) -> str:
        toc_titles = flatten_content_titles(detail.get("content"))
        docx_url = self.fetch_download_url(detail["bbbs"], fmt="docx")
        if not docx_url:
            raise RuntimeError("未获取到 docx 下载地址")

        source_suffix = suffix_from_download_url(docx_url)
        download_path = temp_dir / f"{detail['bbbs']}{source_suffix}"
        curl_download(docx_url, download_path)
        lines = extract_lines_with_fallback(download_path, temp_dir, detail["bbbs"])
        preamble, toc_lines, body_lines = split_docx_sections(detail["title"], lines, toc_titles)

        if not toc_lines:
            toc_lines = [title for title in toc_titles if title not in {detail["title"], "题注", "目录"}]

        return markdown_for_raw(
            detail=detail,
            preamble=preamble,
            toc_lines=toc_lines,
            body_lines=body_lines,
            source_scopes=source_scopes,
        )

    def write_one(self, row: Dict[str, Any], temp_dir: Path) -> None:
        detail = self.fetch_detail(row["bbbs"])
        markdown = self.build_markdown(detail, row.get("_source_scopes", []), temp_dir)

        self.output_dir.mkdir(parents=True, exist_ok=True)
        filename = sanitize_filename(f"{detail['title']}（{effective_date_label(detail)}，{status_label(detail.get('sxx'))}）.md")
        output_path = self.output_dir / filename
        if output_path.exists() and not self.overwrite:
            output_path = self.output_dir / sanitize_filename(
                f"{detail['title']}（{effective_date_label(detail)}，{status_label(detail.get('sxx'))}）__{detail['bbbs']}.md"
            )
        if output_path.exists() and not self.overwrite:
            print(f"[跳过] 已存在：{output_path}")
            return

        output_path.write_text(markdown, encoding="utf-8")
        self.index_rows.append(
            {
                "bbbs": detail["bbbs"],
                "title": detail["title"],
                "hierarchy": detail.get("flxz"),
                "status": status_label(detail.get("sxx")),
                "gbrq": detail.get("gbrq"),
                "sxrq": detail.get("sxrq"),
                "zdjgName": detail.get("zdjgName"),
                "source_scopes": row.get("_source_scopes", []),
                "path": str(output_path),
                "body_hash": text_digest(markdown),
            }
        )
        print(f"[完成] {detail['title']} -> {output_path}")

    def fetch_single_by_bbbs(self, bbbs: str) -> None:
        """定点抓取单部法规（绕过分类枚举）。"""
        row = {"bbbs": bbbs, "title": bbbs, "_source_scopes": ["定点抓取"]}
        with tempfile.TemporaryDirectory(prefix="npc_law_single_") as temp_root:
            self.write_one(row, Path(temp_root))
        if not self.failed_rows:
            self.save_reports()

    def save_reports(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "_raw_index.json").write_text(
            json.dumps(self.index_rows, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (self.output_dir / "_failures.json").write_text(
            json.dumps(self.failed_rows, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def run(self, limit: Optional[int] = None) -> None:
        rows = self.collect_all_rows(limit=limit)
        print(f"[总量] 待处理法规数量：{len(rows)}")
        with tempfile.TemporaryDirectory(prefix="npc_law_raw_only_") as temp_root:
            temp_dir = Path(temp_root)
            for index, row in enumerate(rows, start=1):
                print(f"[进度] {index}/{len(rows)} {row['title']}")
                try:
                    self.write_one(row, temp_dir)
                except Exception as exc:
                    self.failed_rows.append(
                        {
                            "bbbs": row.get("bbbs"),
                            "title": row.get("title"),
                            "error": str(exc),
                            "source_scopes": row.get("_source_scopes", []),
                        }
                    )
                    print(f"[失败] {row.get('title')} -> {exc}", file=sys.stderr)
                time.sleep(self.sleep_seconds)
        self.save_reports()


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()
    print(f"[输出目录] {output_dir}")
    crawler = RawOnlyCrawler(
        output_dir=output_dir,
        page_size=args.page_size,
        sleep_seconds=args.sleep,
        overwrite=args.overwrite,
        scope_code_ids=args.scope_code_ids,
    )
    if args.bbbs:
        print(f"[模式] 定点抓取单部法规 bbbs={args.bbbs}")
        crawler.fetch_single_by_bbbs(args.bbbs)
        return
    crawler.run(limit=args.limit)


if __name__ == "__main__":
    main()
