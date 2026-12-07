"""Office 文档工具测试：Word/Excel 生成、修改、读取、下载链接、权限预设联动。"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.local_runtime import LocalHarnessRuntime
from app.core.office_tools import execute_office_tool
from app.core.workspace_tools import resolve_member

SESSION = "unit-office"


def _run(name: str, args: dict, session: str = SESSION) -> str:
    return asyncio.run(execute_office_tool(session, name, args))


def _target(session: str, rel: str):
    _root, target = resolve_member(session, rel)
    return target


# ---------- 生成后自动补预览 / 下载 ----------

def test_doc_links_suffix_appends_preview_and_download():
    from app.core.run_manager import _doc_links_suffix
    from app.core.workspace_tools import download_url

    url = download_url(SESSION, "reports/数据整理.docx")
    files = {"reports/数据整理.docx": {"name": "数据整理.docx", "url": url}}
    suffix = _doc_links_suffix(files, "已完成文档整理。")
    assert "预览与下载" in suffix
    assert url in suffix and "数据整理.docx" in suffix
    # 模型已自行输出链接时不重复追加
    assert _doc_links_suffix(files, f"已完成。{url}") == ""
    assert _doc_links_suffix({}, "已完成。") == ""


def test_download_url_encodes_chinese_and_space():
    from app.core.workspace_tools import download_url

    url = download_url(SESSION, "reports/数据 整理.docx")
    assert url.startswith(f"/api/workspace/sessions/{SESSION}/download?path=reports/")
    assert "%" in url  # 中文/空格已编码，Markdown 链接不会截断


def test_create_word_with_headings_list_and_table():
    content = (
        "# 巡检报告\n"
        "本月系统整体稳定。\n"
        "\n"
        "## 发现的问题\n"
        "- 磁盘使用率偏高\n"
        "- 慢查询增多\n"
        "\n"
        "| 指标 | 当前值 | 阈值 |\n"
        "| --- | --- | --- |\n"
        "| CPU | 45% | 80% |\n"
        "| 内存 | 72% | 85% |\n"
    )
    result = _run("office__create_word", {"path": "reports/巡检.docx", "title": "月度巡检", "content": content})
    assert "已生成 Word 文档" in result
    assert "/api/workspace/sessions/" in result and "download?path=reports/" in result

    target = _target(SESSION, "reports/巡检.docx")
    assert target.is_file() and target.stat().st_size > 0

    import docx

    doc = docx.Document(str(target))
    texts = [p.text for p in doc.paragraphs if p.text.strip()]
    assert any("巡检报告" in t for t in texts)
    assert any("磁盘使用率偏高" in t for t in texts)
    # 表格真实存在且首行是表头
    assert doc.tables and doc.tables[0].cell(0, 0).text == "指标"
    assert doc.tables[0].cell(1, 1).text == "45%"
    assert doc.tables[0].cell(2, 1).text == "72%"


def test_create_word_empty_content_rejected():
    with pytest.raises(ValueError):
        _run("office__create_word", {"path": "empty.docx", "content": "   "})


def test_modify_word_replace_and_append():
    _run("office__create_word", {"path": "mod.docx", "content": "版本：V1\n状态正常。"})
    result = _run(
        "office__modify_word",
        {"path": "mod.docx", "find": "V1", "replace_with": "V2", "append": "- 新增一节"},
    )
    assert "替换 1 处" in result
    assert "追加" in result

    import docx

    doc = docx.Document(str(_target(SESSION, "mod.docx")))
    texts = "\n".join(p.text for p in doc.paragraphs)
    assert "V2" in texts and "V1" not in texts
    assert "新增一节" in texts


def test_modify_word_missing_file_rejected():
    with pytest.raises(FileNotFoundError):
        _run("office__modify_word", {"path": "no-such.docx", "append": "x"})


# ---------- Excel ----------

def test_create_excel_multi_sheet():
    data = json.dumps(
        {
            "sheets": [
                {"name": "汇总", "headers": ["指标", "数值"], "rows": [["CPU", 45], ["内存", 72]]},
                {"name": "明细", "headers": ["主机", "状态"], "rows": [["node1", "正常"]]},
            ]
        },
        ensure_ascii=False,
    )
    result = _run("office__create_excel", {"path": "data/指标.xlsx", "data": data})
    assert "已生成 Excel 工作簿" in result
    assert "2 个 sheet" in result
    assert "download?path=data/" in result

    from openpyxl import load_workbook

    wb = load_workbook(str(_target(SESSION, "data/指标.xlsx")))
    assert wb.sheetnames == ["汇总", "明细"]
    ws = wb["汇总"]
    assert ws["A1"].value == "指标" and ws["B3"].value == 72
    wb.close()


def test_create_excel_accepts_json_fence_and_bad_json_rejected():
    fenced = '```json\n{"sheets":[{"name":"S","headers":["a"],"rows":[[1]]}]}\n```'
    result = _run("office__create_excel", {"path": "fenced.xlsx", "data": fenced})
    assert "已生成 Excel 工作簿" in result

    with pytest.raises(ValueError, match="JSON"):
        _run("office__create_excel", {"path": "bad.xlsx", "data": "not-json"})


def test_modify_excel_append_set_add_sheet():
    data = json.dumps({"sheets": [{"name": "主表", "headers": ["k", "v"], "rows": [["a", 1]]}]})
    _run("office__create_excel", {"path": "mod.xlsx", "data": data})

    ops = json.dumps(
        {
            "append": [{"sheet": "主表", "rows": [["b", 2], ["c", 3]]}],
            "set": [{"sheet": "主表", "cell": "B1", "value": "数值"}],
            "add_sheet": [{"name": "新增", "headers": ["x"], "rows": [[9]]}],
        }
    )
    result = _run("office__modify_excel", {"path": "mod.xlsx", "data": ops})
    assert "追加 2 行" in result and "写入 主表!B1" in result and "新增 sheet" in result

    from openpyxl import load_workbook

    wb = load_workbook(str(_target(SESSION, "mod.xlsx")))
    ws = wb["主表"]
    assert ws.max_row == 4  # 表头 + 3 行
    assert ws["B1"].value == "数值"
    assert "新增" in wb.sheetnames
    wb.close()


def test_modify_excel_unknown_sheet_rejected():
    with pytest.raises(ValueError, match="sheet 不存在"):
        _run(
            "office__modify_excel",
            {"path": "mod.xlsx", "data": json.dumps({"append": [{"sheet": "不存在", "rows": [[1]]}]})},
        )


# ---------- 读取与校验 ----------

def test_read_document_docx_and_xlsx():
    text = _run("office__read_document", {"path": "reports/巡检.docx"})
    assert "Word 文档" in text and "磁盘使用率偏高" in text

    text = _run("office__read_document", {"path": "data/指标.xlsx"})
    assert "Excel" in text and "汇总" in text and "node1" in text


def test_unsupported_extension_rejected():
    with pytest.raises(ValueError, match="仅支持"):
        _run("office__create_word", {"path": "a.txt", "content": "x"})
    with pytest.raises(ValueError, match="仅支持"):
        _run("office__read_document", {"path": "notes/todo.md"})


def test_path_escape_rejected():
    with pytest.raises(PermissionError):
        _run("office__create_word", {"path": "../evil.docx", "content": "x"})


# ---------- 权限预设联动 ----------

def _runtime(mode: str):
    runtime = LocalHarnessRuntime.__new__(LocalHarnessRuntime)
    runtime.context = SimpleNamespace(access_mode=mode)
    runtime._session_id = "unit-office-acl"
    return runtime


def test_readonly_blocks_office_write_but_allows_read():
    runtime = _runtime("readonly")
    assert "无权限" in runtime._deny_reason("office__create_word")
    assert "无权限" in runtime._deny_reason("office__modify_excel")
    assert runtime._deny_reason("office__read_document") is None


def test_workspace_mode_allows_office_tools():
    runtime = _runtime("workspace")
    assert runtime._deny_reason("office__create_word") is None
    assert runtime._deny_reason("office__modify_word") is None


# ---------- 行内 Markdown 清洗 ----------

def test_word_inline_markdown_become_real_formatting():
    content = (
        "# **重点**报告\n"
        "本周状态：**整体健康**，CPU 使用率 `78%`。\n"
        "- **关注项**：web-server-02\n"
        "| **主机名** | **状态** |\n"
        "| --- | --- |\n"
        "| web-server-02 | **关注** |\n"
    )
    _run("office__create_word", {"path": "inline.docx", "content": content})

    import docx

    doc = docx.Document(str(_target(SESSION, "inline.docx")))
    texts = [p.text for p in doc.paragraphs]
    # 标记符号不应出现在可见文本中，加粗内容变成真实加粗 run
    assert all("**" not in text and "`" not in text for text in texts)
    assert any("整体健康" in text for text in texts)
    bold_runs = [run.text for p in doc.paragraphs for run in p.runs if run.bold]
    assert "整体健康" in bold_runs
    assert doc.tables[0].cell(0, 0).text == "主机名"
    assert doc.tables[0].cell(1, 1).text == "关注"
    # 表头加粗 + 底纹，保证 Word 中表格观感
    assert doc.tables[0].cell(0, 0).paragraphs[0].runs[0].bold is True
    assert 'w:fill="EEF2FF"' in doc.tables[0]._tbl.xml


def test_excel_cells_strip_markdown_markers():
    _run(
        "office__create_excel",
        {
            "path": "inline.xlsx",
            "data": json.dumps(
                {
                    "sheets": [
                        {
                            "name": "S",
                            "headers": ["**主机名**", "`状态`"],
                            "rows": [["node-01", "**正常**"]],
                        }
                    ]
                }
            ),
        },
    )

    from openpyxl import load_workbook

    wb = load_workbook(str(_target(SESSION, "inline.xlsx")))
    ws = wb["S"]
    assert ws["A1"].value == "主机名"
    assert ws["B1"].value == "状态"
    assert ws["B2"].value == "正常"
    # 表头样式：加粗 + 淡紫底纹 + 冻结首行
    assert ws["A1"].font.bold is True
    assert ws["A1"].fill.fgColor.rgb.endswith("EEF2FF")
    assert ws.freeze_panes == "A2"
    wb.close()

