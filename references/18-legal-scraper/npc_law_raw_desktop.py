#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
npc_law_raw_desktop.py —— 国家法律法规数据库（flk.npc.gov.cn）桌面抓取器

用途
----
1. --crawl                按官方分类树批量抓取全文（保留原逻辑，含降级路径）
2. --bbbs <标识>          定点抓取单部法规全文（绕过分级接口，最稳，推荐）
3. --verify-only <标识>   只核验"效力状态 + 条号存在性"，不落盘（联网核验首选）
4. --diff <标识> --local <文件>   官网文本 vs 本地库文本 diff
5. --check-all --manifest <文件>  批量状态巡检（定期防离线库整体过期）

正确性铁律
----------
- 任何一步失败 -> 输出 [待核验]，绝不编造、绝不静默降级；
- 每条输出都带：来源 + 抓取日期 + 效力状态 + 复核建议；
- sxx（列表接口时效性）与 status（详情接口状态）两个字段同时读取，
  语义冲突时一律标 [待核验]。

数据来源：国家法律法规数据库（全国人大官方）https://flk.npc.gov.cn
"""

import argparse
import base64
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime

BASE_URL = "https://flk.npc.gov.cn"
DOWNLOAD_HOST = "https://wb.flk.npc.gov.cn"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DEFAULT_OUTPUT_FOLDER_NAME = "法律法规库"
TARGET_SCOPE_CODE_IDS = [100, 101, 201, 220, 311]
UNKNOWN = "[待核验]"
FETCH_DATE = datetime.now().strftime("%Y-%m-%d")
SOURCE_LABEL = "国家法律法规数据库（全国人大官方）flk.npc.gov.cn"

# 列表/高级检索接口的时效性字段 sxx（取值 1-4）
SXX_MAP = {1: "已废止", 2: "已修改", 3: "现行有效", 4: "尚未生效"}
# 详情接口的 status 字段（实测映射：1=有效 3=尚未生效 5=已修改 7=两种决定 9=已废止）
STATUS_MAP = {1: "有效", 3: "尚未生效", 5: "已修改", 7: "两种决定", 9: "已废止"}

ARTICLE_HEADING_RE = re.compile(r"^(第[一二三四五六七八九十百千万零〇两]+条)[　\s]*(.*)$")
EFFECTIVE_DATE_RE = re.compile(r"自\s*(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日\s*起施行")
MANIFEST_ID_RE = re.compile(r"\b\d{15,25}\b")


class FetchError(Exception):
    """联网抓取失败（网络/接口/解析任一环节），调用方必须转成 [待核验] 提示。"""


def wtag(local):
    return "{%s}%s" % (W_NS, local)


def fetch_json(url, method="GET", params=None, payload=None, retries=3, timeout=30):
    """请求 JSON 接口；重试 retries 次，全部失败抛 FetchError。"""
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": BASE_URL + "/",
        "Origin": BASE_URL,
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
    }
    if params:
        sep = "&" if "?" in url else "?"
        url = url + sep + urllib.parse.urlencode(params)
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            if method.upper() == "POST":
                data = urllib.parse.urlencode(payload or {}).encode("utf-8")
                headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
                req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            else:
                req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
        except Exception as exc:  # noqa: BLE001 网络层统一兜底
            last_err = exc
            if attempt < retries:
                time.sleep(1.0 * attempt)
    raise FetchError("接口请求失败（%d 次重试后）: %s -> %r" % (retries, url, last_err))


def download_file(url, dest_path, retries=3, timeout=60):
    """下载二进制文件到 dest_path；失败抛 FetchError。"""
    headers = {"User-Agent": USER_AGENT, "Referer": BASE_URL + "/"}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)
            return dest_path
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                time.sleep(1.0 * attempt)
    raise FetchError("文件下载失败（%d 次重试后）: %s -> %r" % (retries, url, last_err))


def run_command(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FetchError("命令执行失败 %s: %s" % (cmd, (proc.stderr or "")[-500:]))
    return proc.stdout


def sanitize_filename(name):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(name)).strip()
    return name or "unnamed"


def normalize_id(value):
    """把详情页 URL / base64 参数 / 数字 id 统一成 /api/detail 可用标识。"""
    value = str(value).strip()
    if not value:
        return None
    if value.startswith("http"):
        m = re.search(r"\?([A-Za-z0-9_\-%]+)$", value)
        value = urllib.parse.unquote(m.group(1)) if m else value
    if re.fullmatch(r"\d{15,25}", value):
        return value
    try:
        decoded = base64.b64decode(value + "=" * (-len(value) % 4)).decode("utf-8")
        if re.fullmatch(r"\d{15,25}", decoded):
            return decoded
    except Exception:  # noqa: BLE001 不是 base64，原样透传
        pass
    return value


def paragraph_text(p):
    return "".join(t.text or "" for t in p.iter(wtag("t")))


def table_to_lines(tbl):
    lines = []
    for tr in tbl.iter(wtag("tr")):
        cells = []
        for tc in tr.iter(wtag("tc")):
            cell = "".join(paragraph_text(p) for p in tc.iter(wtag("p")))
            cells.append(cell)
        if cells:
            lines.append(" | ".join(cells))
    return lines


def extract_docx_lines(path):
    """读取 .docx 的 word/document.xml，返回非空行列表（段落 + 表格行）。"""
    with zipfile.ZipFile(path) as zf:
        with zf.open("word/document.xml") as fh:
            root = ET.fromstring(fh.read())
    lines = []
    for child in root.iter():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            lines.append(paragraph_text(child))
        elif tag == "tbl":
            lines.extend(table_to_lines(child))
    return [ln.strip() for ln in lines if ln and ln.strip()]


def convert_document_to_docx(path):
    """macOS textutil 兜底；Windows/Linux 直接失败（诚实提示，不静默降级）。"""
    out = os.path.splitext(path)[0] + "_converted.docx"
    if sys.platform == "darwin":
        run_command(["textutil", "-convert", "docx", "-output", out, path])
        return out
    raise FetchError("docx 解析失败，且当前平台（%s）无 textutil 转换兜底" % sys.platform)


def extract_lines_with_fallback(path):
    try:
        return extract_docx_lines(path)
    except FetchError:
        raise
    except Exception as exc:  # noqa: BLE001
        try:
            return extract_docx_lines(convert_document_to_docx(path))
        except Exception:
            raise FetchError("无法从 %s 提取正文（%r）" % (path, exc)) from exc


def split_docx_sections(lines):
    """按“第X条”标题把正文切成 (条号, 条文行) 列表。"""
    sections, cur_title, cur = [], None, []
    for ln in lines:
        m = ARTICLE_HEADING_RE.match(ln)
        if m:
            if cur_title is not None:
                sections.append((cur_title, cur))
            cur_title = m.group(1)
            rest = m.group(2).strip()
            cur = [rest] if rest else []
        elif cur_title is not None:
            cur.append(ln)
    if cur_title is not None:
        sections.append((cur_title, cur))
    return sections


def sxx_label(sxx):
    try:
        return SXX_MAP.get(int(sxx), UNKNOWN)
    except (TypeError, ValueError):
        return UNKNOWN


def status_label(status):
    try:
        return STATUS_MAP.get(int(status), UNKNOWN)
    except (TypeError, ValueError):
        return UNKNOWN


def clean_field(value):
    if value is None:
        return None
    text = str(value).strip()
    return text if text and text.lower() not in ("none", "null") else None


def effective_from_fields(sxx, status):
    """返回 (是否现行有效, 字段说明, 是否需人工复核, 复核建议)。"""
    sem = []
    s = clean_field(sxx)
    st = clean_field(status)
    if s is not None:
        sem.append(("sxx", s, sxx_label(s)))
    if st is not None:
        sem.append(("status", st, status_label(st)))
    if not sem:
        return None, UNKNOWN, True, "官网接口未返回效力字段（sxx/status 均缺失），须人工核验"
    labels = ["%s=%s（%s）" % (k, v, lb) for k, v, lb in sem]
    effective = [lb for _, _, lb in sem if lb in ("现行有效", "有效")]
    bad = [lb for _, _, lb in sem if lb in ("已废止", "已修改", "尚未生效", "两种决定")]
    if effective and bad:
        return None, "；".join(labels), True, "效力字段语义冲突（同时显示有效与失效），须人工核验"
    if bad:
        return False, "；".join(labels), False, "官网标注“%s”，不可作为现行有效依据" % bad[0]
    if effective:
        return True, "；".join(labels), False, "官网标注现行有效，可按官网文本引用"
    return None, "；".join(labels), True, "效力字段取值无法识别（%s）" % "；".join(labels)


def effective_date_label(lines):
    for ln in lines:
        m = EFFECTIVE_DATE_RE.search(ln)
        if m:
            return "%d年%d月%d日" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return UNKNOWN


def text_digest(text, limit=160):
    text = re.sub(r"\s+", " ", text or "").strip()
    return (text[:limit] + "…") if len(text) > limit else text


def markdown_for_raw(meta, lines):
    out = ["# %s" % (meta.get("title") or UNKNOWN), ""]
    out.append("- 层级：%s" % (meta.get("level") or UNKNOWN))
    out.append("- 制定机关：%s" % (meta.get("office") or UNKNOWN))
    out.append("- 公布日期：%s" % (meta.get("publish") or UNKNOWN))
    out.append("- 生效日期：%s" % effective_date_label(lines))
    out.append("- 效力状态：%s" % (meta.get("status_text") or UNKNOWN))
    out.append("- 时效性/废止日期（官网 expiry）：%s" % (meta.get("expiry") or "无"))
    out.append("- 官网标识：%s" % (meta.get("bbbs") or UNKNOWN))
    out.append("- 来源：%s（抓取日期 %s）" % (SOURCE_LABEL, meta.get("fetch_date") or FETCH_DATE))
    out.append("")
    out.extend(lines)
    return "\n".join(out) + "\n"
class RawOnlyCrawler:
    """按官方分类树批量抓取全文（原逻辑重建，分类接口异常时自动降级）。"""

    def __init__(self, output_dir, page_size=100, sleep=0.1, limit=None, overwrite=False):
        self.output_dir = output_dir
        self.page_size = page_size
        self.sleep = sleep
        self.limit = limit
        self.overwrite = overwrite
        os.makedirs(output_dir, exist_ok=True)

    def fetch_enum_data(self):
        data = fetch_json(BASE_URL + "/law-search/search/enumData")
        return (data.get("data") or {}).get("flfgfl") or []

    def find_node_by_code(self, node, code):
        if str(node.get("codeId")) == str(code):
            return node
        for child in node.get("children") or []:
            found = self.find_node_by_code(child, code)
            if found:
                return found
        return None

    def _collect_code_ids(self, node):
        ids = [node.get("codeId")]
        for child in node.get("children") or []:
            ids.extend(self._collect_code_ids(child))
        return [i for i in ids if i]

    def build_scope_values(self, code_ids=None):
        """三级降级路径生成分类范围 code 值；全部失败则直接用 code_id。"""
        code_ids = code_ids or TARGET_SCOPE_CODE_IDS
        try:
            tree = self.fetch_enum_data()
            values = []
            for code in code_ids:
                for root in tree:
                    node = self.find_node_by_code(root, code)
                    if node:
                        values.extend(self._collect_code_ids(node))
            if values:
                return values
        except FetchError:
            pass
        return [str(c) for c in code_ids]

    def fetch_scope_rows(self, scope_values, page):
        payload = {
            "dataList": [{
                "fieldName": "flfg_code_id",
                "values": scope_values,
                "link": 0,
                "searchType": 2,
            }],
            "pageNum": page,
            "pageSize": self.page_size,
        }
        data = fetch_json(BASE_URL + "/law-search/highSearch/highSearch", method="POST", payload=payload)
        if str(data.get("code")) != "200":
            raise FetchError("高级检索接口返回异常 code=%s" % data.get("code"))
        return list(data.get("rows") or []), int(data.get("total") or 0)

    def collect_all_rows(self, scope_values=None):
        scope_values = scope_values or self.build_scope_values()
        rows, total = self.fetch_scope_rows(scope_values, 1)
        all_rows = list(rows)
        pages = (total + self.page_size - 1) // self.page_size
        for page in range(2, pages + 1):
            if self.limit and len(all_rows) >= self.limit:
                break
            time.sleep(self.sleep)
            try:
                rows, _ = self.fetch_scope_rows(scope_values, page)
            except FetchError:
                continue
            all_rows.extend(rows)
            if self.limit:
                all_rows = all_rows[: self.limit]
        return all_rows


def fetch_detail(docx_id):
    """POST /api/detail 取法规详情；返回 result 字典。"""
    data = fetch_json(BASE_URL + "/api/detail", method="POST", payload={"id": docx_id})
    if isinstance(data, dict):
        if isinstance(data.get("result"), dict):
            return data["result"]
        if isinstance(data.get("data"), dict):
            return data["data"]
    raise FetchError("详情接口返回结构无法识别: %s" % text_digest(str(data), 200))


def pick_body_item(result):
    body = result.get("body") or []
    for item in body:
        if str(item.get("type", "")).upper() == "WORD" and item.get("path"):
            return item
    return body[0] if body else None


def download_docx(result, workdir):
    item = pick_body_item(result)
    if not item:
        raise FetchError("详情接口未返回正文下载链接")
    path = item.get("path") or item.get("url") or ""
    if not path:
        raise FetchError("正文下载链接为空")
    url = path if path.startswith("http") else DOWNLOAD_HOST + path
    os.makedirs(workdir, exist_ok=True)
    dest = os.path.join(workdir, sanitize_filename(result.get("title") or "law") + ".docx")
    return download_file(url, dest)


def locate_article(lines, article):
    """在正文行里定位条号，返回 (原文摘录, 行号)；找不到返回 (None, None)。"""
    target = str(article).strip()
    if not target:
        return None, None
    for i, ln in enumerate(lines):
        if ln.startswith(target):
            excerpt = ln[len(target):].lstrip("　 ：:。—–、")
            if not excerpt:
                for nxt in lines[i + 1:i + 6]:
                    if nxt:
                        excerpt = nxt
                        break
            return (excerpt or UNKNOWN), i
    return None, None


def status_text_from_result(result):
    _, status_text, need_review, note = effective_from_fields(result.get("sxx"), result.get("status"))
    return status_text + ("；" + note if need_review else "")


def build_card(docx_id):
    return {
        "id": docx_id,
        "title": UNKNOWN,
        "level": UNKNOWN,
        "office": UNKNOWN,
        "publish": UNKNOWN,
        "expiry": UNKNOWN,
        "status_text": UNKNOWN,
        "effective": None,
        "need_review": True,
        "note": "",
        "article": None,
        "excerpt": None,
        "fetch_date": FETCH_DATE,
        "source": SOURCE_LABEL,
    }


def verify_card(docx_id, article=None, tmp_dir=None):
    """核验单部法规：详情接口 -> 效力状态；可选下载正文定位条号。"""
    card = build_card(docx_id)
    try:
        result = fetch_detail(docx_id)
    except FetchError as exc:
        card["note"] = "详情接口失败：%s" % exc
        return card
    card["title"] = result.get("title") or UNKNOWN
    card["level"] = result.get("level") or UNKNOWN
    card["office"] = result.get("office") or UNKNOWN
    card["publish"] = result.get("publish") or UNKNOWN
    card["expiry"] = result.get("expiry") or "无"
    card["effective"], card["status_text"], card["need_review"], card["note"] = effective_from_fields(
        result.get("sxx"), result.get("status")
    )
    if article:
        try:
            docx_path = download_docx(result, tmp_dir or tempfile.gettempdir())
            lines = extract_lines_with_fallback(docx_path)
            excerpt, _ = locate_article(lines, article)
            card["article"] = article
            card["excerpt"] = text_digest(excerpt or UNKNOWN)
            if excerpt is None:
                card["note"] += "；正文中未定位到条号“%s”（可能条号已变/文本被拆分），须人工核验" % article
                card["need_review"] = True
        except FetchError as exc:
            card["article"] = article
            card["excerpt"] = UNKNOWN
            card["note"] += "；正文定位失败：%s" % exc
            card["need_review"] = True
    return card


def card_markdown(card):
    lines = [
        "## 条文核验卡",
        "- 法规名称：%s" % card["title"],
        "- 官网标识/ID：%s" % card["id"],
        "- 层级：%s｜制定机关：%s" % (card["level"], card["office"]),
        "- 公布日期：%s｜时效性日期（官网 expiry）：%s" % (card["publish"], card["expiry"]),
        "- 效力状态：%s" % card["status_text"],
    ]
    if card.get("article"):
        lines.append("- 条号定位：%s" % card["article"])
        lines.append("- 原文摘录：%s" % card.get("excerpt", UNKNOWN))
    lines.append("- 来源：%s" % card["source"])
    lines.append("- 抓取日期：%s" % card["fetch_date"])
    lines.append("- 复核建议：%s" % card["note"])
    lines.append("")
    return "\n".join(lines)
def cmd_fetch_by_bbbs(docx_id, output_dir, overwrite=False, tmp_dir=None):
    """定点抓取全文并落盘 Markdown；返回 (目标路径, 提示信息)。"""
    os.makedirs(output_dir, exist_ok=True)
    result = fetch_detail(docx_id)
    workdir = tmp_dir or os.path.join(output_dir, ".tmp")
    docx_path = download_docx(result, workdir)
    lines = extract_lines_with_fallback(docx_path)
    effective, status_text, need_review, note = effective_from_fields(
        result.get("sxx"), result.get("status")
    )
    meta = {
        "title": result.get("title") or UNKNOWN,
        "level": result.get("level") or UNKNOWN,
        "office": result.get("office") or UNKNOWN,
        "publish": result.get("publish") or UNKNOWN,
        "expiry": result.get("expiry") or None,
        "status_text": status_text + ("；" + note if need_review else ""),
        "bbbs": docx_id,
        "fetch_date": FETCH_DATE,
    }
    md = markdown_for_raw(meta, lines)
    fname = "%s_%s.md" % (sanitize_filename(result.get("title") or "law"), docx_id)
    dest = os.path.join(output_dir, fname)
    if os.path.exists(dest) and not overwrite:
        return dest, "目标文件已存在，跳过（--overwrite 可覆盖）"
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(md)
    hint = "抓取成功" if not need_review else "已落盘，但效力状态待核验：" + note
    return dest, hint


def cmd_diff(docx_id, local_path, tmp_dir=None, max_lines=60):
    """官网全文 vs 本地库文本 diff；返回 (差异行列表, 汇总文本, 是否有差异)。"""
    if not local_path or not os.path.exists(local_path):
        raise FetchError("--local 本地库文件不存在: %s" % local_path)
    result = fetch_detail(docx_id)
    docx_path = download_docx(result, tmp_dir or tempfile.gettempdir())
    lines = extract_lines_with_fallback(docx_path)
    remote = markdown_for_raw({
        "title": result.get("title") or UNKNOWN,
        "level": result.get("level") or UNKNOWN,
        "office": result.get("office") or UNKNOWN,
        "publish": result.get("publish") or UNKNOWN,
        "expiry": result.get("expiry") or None,
        "status_text": status_text_from_result(result),
        "bbbs": docx_id,
        "fetch_date": FETCH_DATE,
    }, lines)
    with open(local_path, encoding="utf-8") as fh:
        local_text = fh.read()
    diff = list(difflib.unified_diff(
        local_text.splitlines(), remote.splitlines(),
        fromfile="本地库 " + os.path.basename(local_path),
        tofile="官网 " + (result.get("title") or docx_id), lineterm=""))
    changed = bool(diff)
    summary = "本地库与官网一致，无需刷新" if not changed else (
        "发现 %d 行差异：本地库可能过期，建议刷新" % len(diff)
    )
    return diff[:max_lines], summary, changed


def parse_manifest(path):
    """解析批量巡检清单：每行一个 flk 详情页链接或数字 ID（# 开头为注释）。"""
    entries = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            m = re.search(r"flk\.npc\.gov\.cn[^\s)]*?\?([A-Za-z0-9_\-%]+)", line)
            docx_id = urllib.parse.unquote(m.group(1)) if m else None
            if not docx_id:
                m2 = MANIFEST_ID_RE.search(line)
                docx_id = m2.group(0) if m2 else None
            if not docx_id:
                continue
            title = re.sub(r"[\[\]#*`|>\-]", "", line).strip()
            entries.append((normalize_id(docx_id), title))
    return entries


def cmd_check_all(manifest_path, tmp_dir=None):
    """批量效力巡检；返回退出码（0=全部现行有效，2=存在失效/待核验）。"""
    entries = parse_manifest(manifest_path)
    if not entries:
        raise FetchError("manifest 中未解析到任何法规标识: %s" % manifest_path)
    cards = []
    for docx_id, title in entries:
        card = verify_card(docx_id, article=None, tmp_dir=tmp_dir)
        if title and card["title"] == UNKNOWN:
            card["title"] = title
        cards.append(card)
    ok_n = sum(1 for c in cards if c["effective"] is True)
    bad_n = sum(1 for c in cards if c["effective"] is False)
    review_n = sum(1 for c in cards if c["effective"] is None)
    print("# 批量效力巡检报告")
    print("- 巡检日期：%s" % FETCH_DATE)
    print("- 清单：%s（%d 条）" % (manifest_path, len(cards)))
    print("- 结果：现行有效 %d ／ 失效 %d ／ 待核验 %d" % (ok_n, bad_n, review_n))
    print("")
    print("| 法规名称 | ID | 效力状态 | 结论 |")
    print("|---|---|---|---|")
    for c in cards:
        conclusion = "可引用" if c["effective"] is True else (
            "不可引用" if c["effective"] is False else "待核验")
        print("| %s | %s | %s | %s |" % (
            c["title"].replace("|", "／"), c["id"],
            c["status_text"].replace("|", "／"), conclusion))
    print("")
    for c in cards:
        if c["effective"] is not True:
            print("- [待核验] %s（%s）：%s" % (c["title"], c["id"], c["note"]))
    return 0 if (bad_n == 0 and review_n == 0) else 2


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="npc_law_raw_desktop.py",
        description="国家法律法规数据库桌面抓取/核验器（flk.npc.gov.cn）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python npc_law_raw_desktop.py --verify-only <ID> --article 第十八条\n"
            "  python npc_law_raw_desktop.py --bbbs <ID> --output-dir D:/laws\n"
            "  python npc_law_raw_desktop.py --diff <ID> --local 总则.md\n"
            "  python npc_law_raw_desktop.py --check-all --manifest 16-manifest.md\n"
            "  python npc_law_raw_desktop.py --crawl --scope-code-ids 100,101,201\n"
        ),
    )
    ap.add_argument("--output-dir", default=os.path.join(
        os.path.expanduser("~"), "Desktop", DEFAULT_OUTPUT_FOLDER_NAME),
        help="输出目录（默认 ~/Desktop/法律法规库）")
    ap.add_argument("--page-size", type=int, default=100)
    ap.add_argument("--sleep", type=float, default=0.1, help="批量抓取页间/条间间隔秒数")
    ap.add_argument("--limit", type=int, default=None, help="批量抓取条数上限")
    ap.add_argument("--overwrite", action="store_true", help="已存在目标文件时覆盖")
    ap.add_argument("--scope-code-ids", type=lambda s: [int(x) for x in s.split(",") if x.strip()],
        default=None, help="批量抓取分类 code（默认 100,101,201,220,311）")
    ap.add_argument("--crawl", action="store_true", help="按官方分类批量抓取全文")
    ap.add_argument("--bbbs", metavar="ID", help="定点抓取单部法规全文（数字ID/详情页URL）")
    ap.add_argument("--verify-only", metavar="ID", dest="verify", help="只核验效力状态与条号存在性，不落盘")
    ap.add_argument("--article", metavar="条号", help="配合 --verify-only 定位的条号，如：第十八条")
    ap.add_argument("--diff", metavar="ID", help="抓官网全文并与 --local 指定本地文件 diff")
    ap.add_argument("--local", metavar="FILE", help="--diff 的本地库文件路径")
    ap.add_argument("--check-all", action="store_true", help="按 --manifest 批量巡检效力状态")
    ap.add_argument("--manifest", metavar="FILE", help="批量巡检清单（每行一个 flk 详情页链接或数字ID）")
    args = ap.parse_args(argv)

    try:
        if args.verify:
            card = verify_card(normalize_id(args.verify), article=args.article)
            print(card_markdown(card))
            return 0
        if args.bbbs:
            dest, hint = cmd_fetch_by_bbbs(normalize_id(args.bbbs), args.output_dir,
                                           overwrite=args.overwrite)
            print("已保存：%s" % dest)
            print("提示：%s" % hint)
            return 0
        if args.diff:
            diff_lines, summary, changed = cmd_diff(normalize_id(args.diff), args.local)
            print("## 官网 vs 本地库 diff\n")
            print("\n".join(diff_lines) if diff_lines else "（无差异）")
            print("\n> %s" % summary)
            return 0 if not changed else 2
        if args.check_all:
            return cmd_check_all(args.manifest)
        if args.crawl:
            crawler = RawOnlyCrawler(args.output_dir, page_size=args.page_size,
                                     sleep=args.sleep, limit=args.limit,
                                     overwrite=args.overwrite)
            rows = crawler.collect_all_rows(args.scope_code_ids)
            print("共抓取 %d 部法规，开始逐一下载正文…" % len(rows))
            ok = fail = 0
            for row in rows:
                docx_id = row.get("id")
                if not docx_id:
                    continue
                try:
                    cmd_fetch_by_bbbs(str(docx_id), args.output_dir,
                                      overwrite=args.overwrite)
                    ok += 1
                except FetchError as exc:
                    fail += 1
                    print("[待核验] %s 抓取失败：%s" % (row.get("title") or docx_id, exc))
                time.sleep(args.sleep)
            print("完成：成功 %d，失败 %d（失败项已标 [待核验]）" % (ok, fail))
            return 0 if fail == 0 else 2
        ap.print_help()
        return 0
    except FetchError as exc:
        print("[待核验] 操作失败：%s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())