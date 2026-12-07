"""一键生成智能体：上传文档 / 图片生成配置。

覆盖点：
- Markdown 等文本附件内容进入生成提示词；
- PDF 文本层真实解析（PyMuPDF）；
- 图片附件登记与空/不支持文件的错误边界。
"""
from __future__ import annotations

import base64

import pytest

PROMPT = "根据附件内容创建一个智能体"
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def _capture_prompt(monkeypatch) -> dict:
    captured: dict = {}

    async def fake_request(db, prompt):  # noqa: ANN001
        captured["prompt"] = prompt
        return {}

    from app.core import agent_factory

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    return captured


def test_generate_from_markdown_uses_file_content(client, monkeypatch):
    captured = _capture_prompt(monkeypatch)
    content = "# 需求\n我要一个 Prometheus 告警分析助手，结合日志定位故障。".encode()
    resp = client.post(
        "/api/agents/generate-from-files",
        data={"prompt": PROMPT},
        files=[("files", ("告警助手需求.md", content, "text/markdown"))],
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["config"]["generated_by"] == "rules"
    assert "告警助手需求.md" in captured["prompt"]
    assert "Prometheus" in captured["prompt"]
    assert any("已解析附件" in item for item in data["warnings"])


def test_generate_from_pdf_extracts_text(client, monkeypatch):
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "RAGFlow knowledge base chunking optimization report")
    pdf_bytes = doc.tobytes()
    doc.close()

    captured = _capture_prompt(monkeypatch)
    resp = client.post(
        "/api/agents/generate-from-files",
        data={"prompt": ""},
        files=[("files", ("RAGFlow报告.pdf", pdf_bytes, "application/pdf"))],
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "RAGFlow" in captured["prompt"]
    assert any("已解析附件" in item for item in data["warnings"])
    assert data["config"]["name"]


def test_generate_from_image_is_accepted(client, monkeypatch):
    captured = _capture_prompt(monkeypatch)
    resp = client.post(
        "/api/agents/generate-from-files",
        data={"prompt": "参考这张截图创建助手"},
        files=[("files", ("screenshot.png", PNG_1PX, "image/png"))],
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "screenshot.png" in captured["prompt"]
    assert any("已接收图片" in item for item in data["warnings"])


def test_generate_from_files_rejects_unsupported(client, monkeypatch):
    _capture_prompt(monkeypatch)
    resp = client.post(
        "/api/agents/generate-from-files",
        data={"prompt": PROMPT},
        files=[("files", ("payload.exe", b"MZ\x00\x00", "application/octet-stream"))],
    )
    assert resp.status_code == 400, resp.text
    assert "未能从附件中提取到可用内容" in resp.json()["detail"]


def test_generate_from_files_binds_preselected_capabilities(client, monkeypatch):
    """带附件生成时，预选能力通过 Form 字段透传并强制绑定。"""
    _capture_prompt(monkeypatch)
    plugin = client.post(
        "/api/plugins",
        json={
            "key": "preselect-file-plugin",
            "name": "Excel 解析插件",
            "version": "1.0.0",
            "author": "tester",
            "description": "预选用例",
            "kind": "prompt",
            "system_prompt": "解析表格",
            "tools": [],
            "source": "local",
            "enabled": True,
        },
    ).json()
    skill = client.post(
        "/api/skills",
        json={
            "name": "报告生成技能",
            "description": "预选用例",
            "instruction": "输出分析报告",
            "enabled": True,
        },
    ).json()
    kb = client.post(
        "/api/kb", json={"name": "产品知识库", "description": "预选用例", "enabled": True}
    ).json()
    try:
        resp = client.post(
            "/api/agents/generate-from-files",
            data={
                "prompt": PROMPT,
                "plugin_ids": [plugin["id"]],
                "skill_ids": [skill["id"]],
                "kb_dataset_id": f"own:{kb['id']}",
            },
            files=[("files", ("需求.md", "# 报表助手\n读取 Excel".encode(), "text/markdown"))],
        )
        assert resp.status_code == 200, resp.text
        config = resp.json()["config"]
        assert config["plugin_ids"][0] == plugin["id"]
        assert skill["id"] in config["skill_ids"]
        assert config["kb_dataset_id"] == f"own:{kb['id']}"
        assert config["kb_dataset_name"] == "产品知识库"
    finally:
        client.delete(f"/api/plugins/{plugin['id']}")
        client.delete(f"/api/skills/{skill['id']}")
        client.delete(f"/api/kb/{kb['id']}")
