"""工作区文件工具与 API 测试：路径安全、权限预设联动、工作区浏览/预览/删除。"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.local_runtime import LocalHarnessRuntime
from app.core.workspace_tools import execute_fs_tool, list_dir, read_file, resolve_member


def test_write_read_list_delete():
    session = "unit-fs-basic"
    # 绑定到独立测试目录，避免 PROJECT_ROOT 下真实文件干扰
    asyncio.run(
        execute_fs_tool(session, "fs__write_file", {"path": "notes/todo.md", "content": "hello"},
                        workspace_dir="data/test-artifacts/unit-fs-basic")
    )

    listing = list_dir(session, "notes", workspace_dir="data/test-artifacts/unit-fs-basic")
    assert [item["name"] for item in listing["items"]] == ["todo.md"]

    content = read_file(session, "notes/todo.md", workspace_dir="data/test-artifacts/unit-fs-basic")
    assert content["content"] == "hello"

    removed = asyncio.run(
        execute_fs_tool(session, "fs__delete_file", {"path": "notes/todo.md"},
                        workspace_dir="data/test-artifacts/unit-fs-basic")
    )
    assert "已删除文件" in removed


def test_path_escape_rejected():
    with pytest.raises(PermissionError):
        resolve_member("unit-fs-escape", "../another-session/secret.txt")
    # 绝对路径会被规整为工作区内相对路径，不会逃逸
    root, target = resolve_member("unit-fs-escape", "/etc/passwd")
    assert root in target.parents


def _runtime(mode: str, session: str):
    runtime = LocalHarnessRuntime.__new__(LocalHarnessRuntime)
    runtime.context = SimpleNamespace(access_mode=mode)
    runtime._session_id = session
    return runtime


def test_readonly_blocks_file_write_without_permission():
    runtime = _runtime("readonly", "unit-fs-readonly")
    assert "无权限" in runtime._deny_reason("fs__write_file")
    assert "无权限" in runtime._deny_reason("fs__mkdir")
    assert runtime._deny_reason("fs__list_files") is None
    with pytest.raises(PermissionError):
        asyncio.run(runtime._execute_tool("fs__write_file", {"path": "a.txt", "content": "x"}))


def test_workspace_mode_allows_write_and_denies_delete():
    runtime = _runtime("workspace", "unit-fs-workspace")
    assert runtime._deny_reason("fs__write_file") is None
    assert runtime._deny_reason("fs__mkdir") is None
    assert runtime._deny_reason("fs__delete_file") is not None


def test_workspace_api_list_preview_delete(client):
    resp = client.post("/api/sessions", json={"title": "workspace-api"})
    assert resp.status_code == 201
    session_id = resp.json()["id"]
    # 绑定到独立测试目录，避免 PROJECT_ROOT 下真实文件干扰
    client.post(
        f"/api/workspace/sessions/{session_id}/workspace",
        json={"path": "data/test-artifacts/workspace-api"},
    )
    asyncio.run(
        execute_fs_tool(session_id, "fs__write_file", {"path": "report.md", "content": "# hi"},
                        workspace_dir="data/test-artifacts/workspace-api")
    )

    files = client.get(f"/api/workspace/sessions/{session_id}/files")
    assert files.status_code == 200
    assert files.json()["items"][0]["name"] == "report.md"

    preview = client.get(
        f"/api/workspace/sessions/{session_id}/file", params={"path": "report.md"}
    )
    assert preview.status_code == 200
    assert preview.json()["content"] == "# hi"

    status = client.get(f"/api/workspace/sessions/{session_id}/summary")
    assert status.status_code == 200
    assert status.json()["file_count"] == 1

    removed = client.delete(
        f"/api/workspace/sessions/{session_id}/file", params={"path": "report.md"}
    )
    assert removed.status_code == 200

    after = client.get(f"/api/workspace/sessions/{session_id}/files")
    assert after.json()["items"] == []


def test_workspace_api_missing_file(client):
    resp = client.post("/api/sessions", json={"title": "workspace-404"})
    assert resp.status_code == 201
    session_id = resp.json()["id"]
    # 绑定到独立测试目录，避免 PROJECT_ROOT 下真实文件干扰
    client.post(
        f"/api/workspace/sessions/{session_id}/workspace",
        json={"path": "data/test-artifacts/workspace-404"},
    )
    missing = client.get(
        f"/api/workspace/sessions/{session_id}/file", params={"path": "nope.md"}
    )
    assert missing.status_code == 404


def test_bind_session_workspace_switches_agent_scope(client):
    session_id = client.post("/api/sessions", json={"title": "bind-ws"}).json()["id"]

    bound = client.post(
        f"/api/workspace/sessions/{session_id}/workspace", json={"path": "shared/team-a"}
    )
    assert bound.status_code == 200
    assert bound.json()["workspace_dir"] == "shared/team-a"
    assert bound.json()["is_default"] is False

    asyncio.run(
        execute_fs_tool(
            session_id, "fs__write_file", {"path": "a.md", "content": "x"}, workspace_dir="shared/team-a"
        )
    )
    listing = client.get(f"/api/workspace/sessions/{session_id}/files")
    assert [item["name"] for item in listing.json()["items"]] == ["a.md"]

    reset = client.post(f"/api/workspace/sessions/{session_id}/workspace", json={})
    assert reset.json()["is_default"] is True
    # reset 后回到默认 workspace（PROJECT_ROOT），不再是空列表


def test_bind_workspace_rejects_escape(client):
    session_id = client.post("/api/sessions", json={"title": "bind-escape"}).json()["id"]
    resp = client.post(
        f"/api/workspace/sessions/{session_id}/workspace", json={"path": "../escape"}
    )
    assert resp.status_code == 403


def test_browse_workspace_dirs(client, tmp_path):
    sample = tmp_path / "browse-sample"
    (sample / "child").mkdir(parents=True)

    res = client.get("/api/workspace/dirs", params={"path": str(sample)})
    assert res.status_code == 200
    body = res.json()
    assert [item["name"] for item in body["items"]] == ["child"]
    assert body["parent"] == str(tmp_path.resolve())

    overview = client.get("/api/workspace/dirs").json()
    assert overview["items"] == []
    assert any(root["name"] == "用户目录" for root in overview["roots"])


def test_bind_absolute_workspace(client, tmp_path):
    session_id = client.post("/api/sessions", json={"title": "bind-abs"}).json()["id"]
    target = tmp_path / "agent-project"

    bound = client.post(
        f"/api/workspace/sessions/{session_id}/workspace", json={"path": str(target)}
    )
    assert bound.status_code == 200
    assert bound.json()["root"] == str(target.resolve())

    asyncio.run(
        execute_fs_tool(
            session_id,
            "fs__write_file",
            {"path": "notes/plan.md", "content": "ok"},
            workspace_dir=str(target),
        )
    )
    assert (target / "notes" / "plan.md").read_text(encoding="utf-8") == "ok"

    listing = client.get(f"/api/workspace/sessions/{session_id}/files", params={"path": "notes"})
    assert [item["name"] for item in listing.json()["items"]] == ["plan.md"]


def test_agent_writes_into_bound_workspace(monkeypatch):
    from app.core.local_runtime import LocalHarnessRuntime

    runtime = LocalHarnessRuntime(_agent_context("workspace"))
    runtime.context.workspace_dir = "projects/demo"
    monkeypatch.setattr(
        runtime,
        "_stream_once",
        _fake_model("fs__write_file", {"path": "hello.txt", "content": "hi"}, "done"),
    )
    result = asyncio.run(
        runtime.run("unit-agent-bound", [{"type": "text", "text": "新建文件"}])
    )
    tool_results = [e for e in result.events if e["type"] == "tool/result"]
    assert tool_results and "已创建文件" in tool_results[0]["content"]
    assert (
        read_file("unit-agent-bound", "hello.txt", workspace_dir="projects/demo")["content"] == "hi"
    )


def _agent_context(mode: str):
    from app.core.dsh_runtime import ModelParams, RuntimeContext

    return RuntimeContext(
        model_params=ModelParams(
            provider="openai", model="gpt-4o-mini", base_url="http://fake", api_key="sk-test"
        ),
        access_mode=mode,
    )


def _fake_model(tool_name: str, args: dict, final_text: str):
    """模拟一次「模型请求工具 → 收到结果 → 输出最终回答」的流式往返。"""
    state = {"round": 0}

    async def fake_stream_once(url, headers, payload, emit, live=False):
        state["round"] += 1
        if state["round"] == 1:
            return (
                "",
                "",
                [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": tool_name, "arguments": json.dumps(args)},
                    }
                ],
                "tool_calls",
            )
        return final_text, "", [], "stop"

    return fake_stream_once


def test_agent_creates_file_in_workspace(monkeypatch):
    from app.core.local_runtime import LocalHarnessRuntime

    runtime = LocalHarnessRuntime(_agent_context("workspace"))
    monkeypatch.setattr(
        runtime,
        "_stream_once",
        _fake_model(
            "fs__write_file",
            {"path": "demo/hello.txt", "content": "hi"},
            "已创建文件 demo/hello.txt",
        ),
    )
    result = asyncio.run(
        runtime.run("unit-agent-create", [{"type": "text", "text": "帮我新建一个文件"}])
    )
    assert "已创建文件" in result.final_response
    assert read_file("unit-agent-create", "demo/hello.txt")["content"] == "hi"
    tool_results = [e for e in result.events if e["type"] == "tool/result"]
    assert tool_results and tool_results[0]["is_error"] is False


def test_malformed_tool_arguments_are_not_refed_to_model(monkeypatch):
    """残缺 JSON 参数：不执行工具，且回灌历史中的参数必须是合法 JSON。

    部分 OpenAI 兼容网关（如自建 qwen）会用 JSON.parse 校验历史 tool_calls，
    残缺参数会导致整轮请求返回 MALFORMED_RESPONSE；平台必须先净化再回灌。
    """
    runtime = LocalHarnessRuntime(_agent_context("workspace"))
    round_state = {"round": 0}
    payloads: list[dict] = []

    async def fake_stream_once(url, headers, payload, emit, live=False):
        round_state["round"] += 1
        payloads.append(payload)
        if round_state["round"] == 1:
            return (
                "",
                "",
                [
                    {
                        "id": "call_bad",
                        "type": "function",
                        "function": {
                            "name": "fs__write_file",
                            # 模拟输出被截断：缺少 content 与收尾引号 / 花括号
                            "arguments": '{"path": "demo/bad.txt", "content": "oops',
                        },
                    }
                ],
                "length",
            )
        return "已根据提示重新生成", "", [], "stop"

    monkeypatch.setattr(runtime, "_stream_once", fake_stream_once)
    result = asyncio.run(
        runtime.run("unit-agent-bad-args", [{"type": "text", "text": "写一个文件"}])
    )

    tool_results = [e for e in result.events if e["type"] == "tool/result"]
    assert tool_results and tool_results[0]["is_error"] is True
    assert "不是合法的 JSON" in tool_results[0]["content"]

    # 第二轮回灌的 assistant.tool_calls.arguments 必须是合法 JSON（空对象占位）
    assistant_calls = [
        message
        for message in payloads[1]["messages"]
        if message.get("role") == "assistant" and message.get("tool_calls")
    ]
    assert assistant_calls
    for call in assistant_calls[-1]["tool_calls"]:
        assert json.loads(call["function"]["arguments"]) == {}

    with pytest.raises(FileNotFoundError):
        read_file("unit-agent-bad-args", "demo/bad.txt")


def test_public_download_url_carries_agent_token():
    from app.core import workspace_tools

    workspace_tools.set_public_download("agent_demo", "wxk_demo")
    try:
        url = workspace_tools.download_url("sess1", "reports/值班 交接.docx")
    finally:
        workspace_tools.clear_public_download()
    assert url.startswith("/api/public/agents/agent_demo/workspace/sess1/download?")
    assert "token=wxk_demo" in url
    assert "reports/%E5%80%BC%E7%8F%AD%20%E4%BA%A4%E6%8E%A5.docx" in url
    assert workspace_tools.download_url("sess2", "a.txt").startswith(
        "/api/workspace/sessions/sess2/download"
    )


def test_agent_readonly_reports_no_permission(monkeypatch):
    from app.core.local_runtime import LocalHarnessRuntime

    runtime = LocalHarnessRuntime(_agent_context("readonly"))
    monkeypatch.setattr(
        runtime,
        "_stream_once",
        _fake_model(
            "fs__write_file",
            {"path": "demo/blocked.txt", "content": "x"},
            "当前为只读模式，没有权限新建文件",
        ),
    )
    result = asyncio.run(
        runtime.run("unit-agent-readonly", [{"type": "text", "text": "帮我新建一个文件"}])
    )
    tool_results = [e for e in result.events if e["type"] == "tool/result"]
    assert tool_results and tool_results[0]["is_error"] is True
    assert "无权限" in tool_results[0]["content"]
    with pytest.raises(FileNotFoundError):
        read_file("unit-agent-readonly", "demo/blocked.txt")
