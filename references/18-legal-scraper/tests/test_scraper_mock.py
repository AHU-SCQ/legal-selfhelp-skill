# -*- coding: utf-8 -*-
"""离线 mock 测试：不联网，伪造 flk.npc.gov.cn 接口与 docx，验证抓取器各子命令。"""
import io
import os
import sys
import tempfile
import zipfile
import contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
if os.path.exists(os.path.join(PARENT, "npc_law_raw_desktop.py")):
    MODULE_DIR = PARENT  # 测试放在脚本同级的 tests/ 下
else:
    MODULE_DIR = os.path.join(PARENT, "outputs", "legal-selfhelp-skill-fixed",
                              "references", "18-legal-scraper")
sys.path.insert(0, MODULE_DIR)

import npc_law_raw_desktop as scraper  # noqa: E402

DOCX_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body>
<w:p><w:r><w:t>中华人民共和国民法典</w:t></w:r></w:p>
<w:p><w:r><w:t>第一编 总则</w:t></w:r></w:p>
<w:p><w:r><w:t>第一条　为了保护民事主体的合法权益，调整民事关系，维护社会和经济秩序，适应中国特色社会主义发展要求，弘扬社会主义核心价值观，根据宪法，制定本法。</w:t></w:r></w:p>
<w:p><w:r><w:t>第十八条　成年人为完全民事行为能力人，可以独立实施民事法律行为。十六周岁以上的未成年人，以自己的劳动收入为主要生活来源的，视为完全民事行为能力人。</w:t></w:r></w:p>
<w:p><w:r><w:t>本法自2021年1月1日起施行。</w:t></w:r></w:p>
</w:body>
</w:document>
"""

DETAILS = {
    "1001": {  # 民法典：详情接口只有 status=1（有效）
        "result": {
            "title": "中华人民共和国民法典", "level": "法律", "office": "全国人民代表大会",
            "publish": "2020-05-28 00:00:00", "expiry": None, "status": "1",
            "body": [{"path": "/xffl/WORD/mock.docx", "type": "WORD"}],
        }
    },
    "1002": {  # 婚姻法：sxx 与 status 均指向已废止（一致）
        "result": {
            "title": "中华人民共和国婚姻法", "level": "法律", "office": "全国人民代表大会常务委员会",
            "publish": "2001-04-28 00:00:00", "expiry": "2021-01-01 00:00:00",
            "sxx": "1", "status": "9",
            "body": [{"path": "/xffl/WORD/mock2.docx", "type": "WORD"}],
        }
    },
    "1003": {  # 冲突场景：sxx=3 现行有效 但 status=9 已废止
        "result": {
            "title": "测试冲突法", "level": "法律", "office": "测试机关",
            "publish": "2020-01-01 00:00:00", "expiry": None,
            "sxx": "3", "status": "9",
            "body": [{"path": "/xffl/WORD/mock3.docx", "type": "WORD"}],
        }
    },
}


def mock_download(url, dest_path, retries=3, timeout=60):
    with zipfile.ZipFile(dest_path, "w") as zf:
        zf.writestr("word/document.xml", DOCX_XML)
    return dest_path


def mock_fetch_json(url, method="GET", params=None, payload=None, retries=3, timeout=30):
    if url.endswith("/api/detail"):
        docx_id = str((payload or {}).get("id"))
        if docx_id == "1004":
            raise scraper.FetchError("模拟网络不可达")
        item = DETAILS.get(docx_id)
        if not item:
            raise scraper.FetchError("模拟：未找到该法规")
        return item
    if url.endswith("/law-search/highSearch/highSearch"):
        return {"code": "200", "total": 1, "rows": [{"id": "1001", "title": "中华人民共和国民法典"}]}
    if url.endswith("/law-search/search/enumData"):
        return {"data": {"flfgfl": [{"codeId": "100", "children": [{"codeId": "10001"}]}]}}
    raise scraper.FetchError("模拟：未预期的接口 " + url)


scraper.fetch_json = mock_fetch_json
scraper.download_file = mock_download
scraper.time.sleep = lambda *a, **k: None

PASS = []
FAIL = []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("[PASS] " + name)
    else:
        FAIL.append(name)
        print("[FAIL] " + name + ("  -> " + str(detail) if detail else ""))


def run_main(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = scraper.main(argv)
    return code, buf.getvalue()


def main():
    # 1. verify-only 现行有效 + 条号定位
    card = scraper.verify_card("1001", article="第十八条")
    check("verify:effective", card["effective"] is True, card)
    check("verify:status_text", "现行有效" in card["status_text"] or "有效" in card["status_text"], card["status_text"])
    check("verify:article_found", card["excerpt"] and "完全民事行为能力人" in card["excerpt"], card.get("excerpt"))
    check("verify:meta", card["title"] == "中华人民共和国民法典" and card["publish"].startswith("2020"), card)
    check("verify:source+date", card["source"].startswith("国家法律法规数据库") and card["fetch_date"], card)
    check("verify:no_review", card["need_review"] is False, card)

    # 2. 已废止
    card2 = scraper.verify_card("1002")
    check("verify:repealed", card2["effective"] is False and "已废止" in card2["status_text"], card2)

    # 3. sxx/status 冲突 -> 待核验
    card3 = scraper.verify_card("1003")
    check("verify:conflict", card3["effective"] is None and card3["need_review"] is True
          and "冲突" in card3["note"], card3)

    # 4. 网络失败 -> 待核验
    card4 = scraper.verify_card("1004")
    check("verify:net_fail", card4["need_review"] is True and "详情接口失败" in card4["note"], card4)
    check("verify:no_fabrication", card4["title"] == scraper.UNKNOWN, card4["title"])

    # 5. --bbbs 定点抓取落盘
    with tempfile.TemporaryDirectory() as td:
        dest, hint = scraper.cmd_fetch_by_bbbs("1001", td, overwrite=True)
        check("bbbs:file_exists", os.path.exists(dest), dest)
        with open(dest, encoding="utf-8") as fh:
            content = fh.read()
        check("bbbs:title", "# 中华人民共和国民法典" in content, dest)
        check("bbbs:status", "效力状态" in content and "有效" in content, content[:200])
        check("bbbs:source", "来源" in content and "抓取日期" in content and "flk.npc.gov.cn" in content, content[:300])
        check("bbbs:fulltext", "第十八条　成年人为完全民事行为能力人" in content, content[:500])
        check("bbbs:effective_date", "2021年1月1日" in content, content[:500])

        # 6. --diff 与本地一致
        diff_lines, summary, changed = scraper.cmd_diff("1001", dest)
        check("diff:identical", changed is False and "无需刷新" in summary, summary)

        # 7. --diff 本地库过期
        local_old = os.path.join(td, "local_old.md")
        with open(local_old, "w", encoding="utf-8") as fh:
            fh.write("# 中华人民共和国民法典\n\n（旧版正文，缺少第十八条）\n")
        diff_lines, summary, changed = scraper.cmd_diff("1001", local_old)
        check("diff:changed", changed is True and "建议刷新" in summary, summary)
        check("diff:lines", len(diff_lines) > 0, diff_lines[:3])

    # 8. --check-all 批量巡检（1 现行有效 + 1 已废止 -> 退出码 2）
    with tempfile.TemporaryDirectory() as td:
        manifest = os.path.join(td, "manifest.md")
        with open(manifest, "w", encoding="utf-8") as fh:
            fh.write("# 巡检清单\n")
            fh.write("- 民法典 https://flk.npc.gov.cn/detail2.html?1001\n")
            fh.write("- 婚姻法 https://flk.npc.gov.cn/detail2.html?1002\n")
        code, out = run_main(["--check-all", "--manifest", manifest])
        check("checkall:exit2", code == 2, code)
        check("checkall:summary", "现行有效 1" in out and "失效 1" in out, out)
        check("checkall:table", "可引用" in out and "不可引用" in out, out)

    # 9. main --verify-only 输出条文卡
    code, out = run_main(["--verify-only", "1001", "--article", "第十八条"])
    check("main:verify_code", code == 0, code)
    check("main:verify_card", "条文核验卡" in out and "来源" in out and "抓取日期" in out, out[:300])

    # 10. 无效用法 -> 帮助/退出码 0（无网络调用）
    code, out = run_main([])
    check("main:usage", code == 0 and "usage" in out.lower(), code)

    print("\n===== 结果：%d 通过，%d 失败 =====" % (len(PASS), len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())