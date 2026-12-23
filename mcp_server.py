# -*- coding: utf-8 -*-
"""TOMOAI 自动化剪辑工作台 · MCP server（stdio / JSON-RPC 2.0，仅标准库）

不装 mcp / fastmcp 也能跑：按 MCP 规范逐行读写 JSON-RPC 消息，
把 tools/call 转发到本目录工作台 的 HTTP 接口。能力清单来自 /api/tools，
所以 CLI 与 MCP 永远看见同一套工具，不会两边各维护一份。

启动（由 MCP 客户端拉起，不要手动前台跑）：
    python mcp_server.py

环境变量：STUDIO_BASE（默认自动检测）
所有日志走 stderr，stdout 只输出协议消息。
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
import studio_cli as cli

PROTOCOL = "2024-11-05"
SERVER_INFO = {"name": "ai-podcast-studio", "version": "1.0.0"}

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def log(msg):
    sys.stderr.write("[mcp] %s\n" % msg)
    sys.stderr.flush()


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def ok(rid, result):
    if rid is not None:
        send({"jsonrpc": "2.0", "id": rid, "result": result})


def fail(rid, code, msg):
    if rid is not None:
        send({"jsonrpc": "2.0", "id": rid,
              "error": {"code": code, "message": str(msg)}})


def tools_schema(t):
    """按 manifest 的 params 生成宽松的 inputSchema；额外字段一律放行。"""
    props = {}
    for p in t.get("params", []):
        props[p] = {"type": "string", "description": "参数 %s" % p}
    props["body"] = {"type": "object", "description": "POST/DELETE 的请求体，可写任意草稿字段"}
    props["query"] = {"type": "object", "description": "追加的 URL 查询参数"}
    return {"type": "object", "properties": props, "additionalProperties": True}


def tool_defs():
    out = []
    for t in cli.manifest():
        out.append({"name": t["name"],
                    "description": "[%s %s] %s" % (t["method"], t["path"], t["description"]),
                    "inputSchema": tools_schema(t)})
    return out


def handle(msg):
    method = msg.get("method")
    rid = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        return ok(rid, {"protocolVersion": PROTOCOL,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": SERVER_INFO})
    if method in ("notifications/initialized", "notifications/cancelled"):
        return                                    # 通知没有响应
    if method == "ping":
        return ok(rid, {})
    if method == "tools/list":
        return ok(rid, {"tools": tool_defs()})
    if method == "resources/list":
        return ok(rid, {"resources": []})
    if method == "resources/templates/list":
        return ok(rid, {"resourceTemplates": []})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            res = cli.call_tool(name, args)
            text = json.dumps(res, ensure_ascii=False, indent=2)
            is_err = isinstance(res, dict) and (res.get("ok") is False or bool(res.get("error")))
            return ok(rid, {"content": [{"type": "text", "text": text}],
                            "isError": bool(is_err)})
        except Exception as e:
            return ok(rid, {"content": [{"type": "text",
                                         "text": json.dumps({"ok": False, "error": str(e)},
                                                            ensure_ascii=False)}],
                            "isError": True})
    if rid is not None:
        return fail(rid, -32601, "Method not found: %s" % method)


def main():
    log("ready, base=%s" % (cli.BASE or "auto"))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as e:
            log("bad json: %s" % e)
            continue
        if isinstance(msg, list):                 # 批量请求
            for m in msg:
                handle(m)
        elif isinstance(msg, dict):
            try:
                handle(msg)
            except Exception as e:
                fail(msg.get("id"), -32603, "%s: %s" % (type(e).__name__, e))
        else:
            log("ignored: %r" % type(msg))


if __name__ == "__main__":
    main()
