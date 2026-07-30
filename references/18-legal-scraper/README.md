# C18 · 官方法规抓取器（国家法律法规数据库）

数据源：中华人民共和国国家法律法规数据库 <https://flk.npc.gov.cn/>（最权威官方源，免费公开）。

## 它能解决什么
直接从官方源抓取**任意**法律法规的逐字 Markdown（含题注、目录、正文、效力状态/生效日期），
用于：
- 刷新 `16-civil-code/`（民法典）等离线文本的版本；
- 补齐 `15-entity-law-library.md` / `17-civil-interpretations/` 未覆盖的法规；
- 提交法院前引用某条文的**逐字官方原文**。

## 环境
- Python 3.9+（纯标准库，无需 `pip install`）。
- 依赖系统命令 `curl`（Windows 10/11、macOS、Linux 均自带）。
- 需在**能正常访问 flk.npc.gov.cn 的机器**上运行（普通家庭/办公网络通常可用；
  部分云/沙箱出口 IP 可能被该站拦截，返回 `enumData 系统异常`，此时请用下方"定点模式"或在本机运行）。

## 用法
```bash
# 1) 分类/全量抓取（依赖官网 enumData 分类树，需网络正常）
python npc_law_raw_desktop.py --output-dir "D:/法律法规库"
python npc_law_raw_desktop.py --limit 5 --output-dir "D:/test"   # 先小规模测试
python npc_law_raw_desktop.py --overwrite --output-dir "D:/法律法规库"   # 刷新覆盖

# 2) 定点抓取单部法规（最稳，绕过分类枚举；enumData 不可用时也行）
#    在 flk.npc.gov.cn 打开目标法规，地址栏/接口里的 bbbs 即其标识
python npc_law_raw_desktop.py --bbbs <bbbs标识> --output-dir "D:/法律法规库"

# 3) 手动指定分类码（enumData 不可用且不知 bbbs 时）
python npc_law_raw_desktop.py --scope-code-ids 100,101,201,220,311 --output-dir "D:/法律法规库"
```

## 输出
- 每部法规一个 `.md`（文件名含名称+生效日期+效力状态）。
- `_raw_index.json`：元数据+正文哈希索引。
- `_failures.json`：失败项（旧版 `.doc` 在 Windows 上可能进此文件，标准 `.docx` 正常）。

## 安全说明
脚本仅向 `flk.npc.gov.cn` 发请求，无密钥、无第三方外联、无注入、无破坏性操作；
默认输出到指定 `--output-dir`（请用你自己的目录，勿指向系统目录）。

## 注意
抓回的是官方公布文本，引用前仍建议与官网当前版本核对（法律会修订）。
本工具不构成法律意见。
