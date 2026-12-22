#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# MCP 는 UTF-8 JSON-RPC 다. 한국어 윈도우는 표준 입출력이 cp949 라 한글이 깨지므로 고정한다.
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT)


from app.core.logging import setup_logging

setup_logging(stream=sys.stderr)
_PROTOCOL_OUT = sys.stdout
sys.stdout = sys.stderr


PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "regulation-agent", "version": "1.0.0"}
CAPABILITIES: dict = {}


def respond(msg_id, result=None, error=None) -> None:
    payload = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    _PROTOCOL_OUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _PROTOCOL_OUT.flush()


def on_initialize(msg_id, params: dict) -> None:
    respond(msg_id, {"protocolVersion": PROTOCOL_VERSION,
                     "capabilities": CAPABILITIES, "serverInfo": SERVER_INFO})


def on_ping(msg_id, params: dict) -> None:
    respond(msg_id, {})


METHODS = {"initialize": on_initialize, "ping": on_ping}


def handle(message: dict) -> None:
    msg_id = message.get("id")
    if msg_id is None:
        return
    fn = METHODS.get(message.get("method"))
    if fn is None:
        respond(msg_id, error={"code": -32601,
                               "message": f"지원하지 않는 메서드: {message.get('method')}"})
        return
    fn(msg_id, message.get("params") or {})


from app.tools import registry

USER_TOOLS = ("get_document_versions", "search_documents")
MCP_USER = {"id": "mcp", "name": "MCP", "clearance": "일반", "dept_id": ""}


def _exposed() -> dict:
    registry.load_all()
    return {t.name: t for t in registry.all_tools() if t.side_effect is registry.SideEffect.NONE}


def on_tools_list(msg_id, params: dict) -> None:
    tools = []
    for t in _exposed().values():
        props = dict(t.schema["input_schema"]["properties"])
        schema = {**t.schema["input_schema"], "properties": props}
        tools.append({"name": t.name, "description": t.description, "inputSchema": schema})
    respond(msg_id, {"tools": tools})


CAPABILITIES["tools"] = {}
METHODS["tools/list"] = on_tools_list


def on_tools_call(msg_id, params: dict) -> None:
    name = params.get("name")
    args = dict(params.get("arguments") or {})
    tool = _exposed().get(name)
    if tool is None:
        respond(msg_id, error={"code": -32601, "message": f"알 수 없는 도구: {name}"})
        return
    args.pop("clearance", None)
    ours = {"user": MCP_USER} if name in USER_TOOLS else {}
    try:
        out = tool.run(**args, **ours)
    except Exception as exc:
        respond(msg_id, {"content": [{"type": "text", "text": f"도구 실행 중 오류: {exc}"}],
                         "isError": True})
        return
    text = json.dumps(out, ensure_ascii=False, default=str)
    respond(msg_id, {"content": [{"type": "text", "text": text}], "isError": "error" in out})


METHODS["tools/call"] = on_tools_call


def main() -> int:
    print("[regulation-agent MCP] 메서드 " + " · ".join(METHODS), file=sys.stderr)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        handle(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
