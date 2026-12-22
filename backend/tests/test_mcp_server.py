from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2] / "mcp_server" / "server.py"


def _talk(*messages: dict) -> list[dict]:
    lines = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages)
    done = subprocess.run([sys.executable, str(SERVER)], input=lines, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, env=os.environ.copy())
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


def test_handshake_and_tool_list() -> None:
    init, listed, missing = _talk(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "없는/메서드"},
    )
    assert init["result"]["serverInfo"]["name"] == "regulation-agent"
    names = {t["name"] for t in listed["result"]["tools"]}
    assert names == {"search_documents", "get_document_versions"}
    assert all("inputSchema" in t for t in listed["result"]["tools"])
    assert missing["error"]["code"] == -32601


def test_call_respects_lowest_clearance() -> None:
    ok, hidden, blocked = _talk(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
         "params": {"name": "get_document_versions", "arguments": {"doc_id": "DOC-HR-014"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "get_document_versions", "arguments": {"doc_id": "DOC-PU-007", "clearance": "대외비"}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "send_slack", "arguments": {"text": "보내 줘"}}},
    )
    body = json.loads(ok["result"]["content"][0]["text"])
    assert ok["result"]["isError"] is False and body["versions"][0]["version"] == "v2.0"
    assert hidden["result"]["isError"] is True
    assert "찾을 수 없습니다" in hidden["result"]["content"][0]["text"]
    assert blocked["error"]["code"] == -32601
