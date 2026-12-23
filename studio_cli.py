# -*- coding: utf-8 -*-
"""TOMOAI 自动化剪辑工作台 · 命令行接口（给其他 agent / 脚本调用）

只用标准库。所有命令都走本项目的本地服务，输出统一 JSON，方便程序解析。

    python studio_cli.py tools                      # 列出全部能力
    python studio_cli.py drafts                     # 草稿箱
    python studio_cli.py get 20261114-003501
    python studio_cli.py status 20261114-003501 published
    python studio_cli.py set 20261114-003501 title=窗边摄影
    python studio_cli.py analyze --id 20261114-003501
    python studio_cli.py titles --id 20261114-003501
    python studio_cli.py kb-search "爆款标题 开篇" --limit 10
    python studio_cli.py kb-read "02.领域/0.内容创作系统/🔥00.素材库/开篇模板/xxx.md"
    python studio_cli.py call update_draft id=... big_title=... small_title=...
    python studio_cli.py raw GET /api/health

约定：
- value 里 @文件路径 会读成字符串，@- 读 stdin；合法 JSON（数字/布尔/数组/对象）自动解析。
- STUDIO_BASE 环境变量可改服务地址；--compact 输出单行 JSON。
- 失败返回 exit code 1 + {"ok":false,"error":...}。
"""
from pathlib import Path
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("STUDIO_BASE", "").rstrip("/")
TIMEOUT = 300

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")


def request(method, path, body=None, query=None):
    global BASE
    if not BASE:
        import server
        port, running = server._launch_target()
        if not running:
            raise RuntimeError("请先启动本目录的工作台（python server.py --open）")
        BASE = "http://127.0.0.1:%d" % port
    url = BASE + path
    if query:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(
            {k: v for k, v in query.items() if v is not None and v != ""})
    data = None
    headers = {"Accept": "application/json"}
    if isinstance(body, bytes):
        data = body
        headers["Content-Type"] = "application/octet-stream"
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read().decode("utf-8")
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {"ok": True, "raw": raw}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"ok": False, "error": "HTTP %s: %s" % (e.code, raw[:300])}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def manifest():
    r = request("GET", "/api/tools")
    return r.get("tools", [])


def tool(name):
    for t in manifest():
        if t["name"] == name:
            return t
    return None


def call_tool(name, args):
    t = tool(name)
    if not t:
        return {"ok": False, "error": "没有这个能力：%s（跑 tools 看清单）" % name}
    args = dict(args or {})
    path = t["path"]
    if "{id}" in path:
        did = args.pop("id", None)
        if not did:
            return {"ok": False, "error": "%s 需要 id" % name}
        path = path.replace("{id}", urllib.parse.quote(str(did), safe=""))
    body = args.pop("body", None)
    query = args.pop("query", None)
    if t["method"] == "GET":
        q = dict(query or {})
        q.update(args)
        return request("GET", path, query=q)
    b = dict(body) if isinstance(body, dict) else {}
    b.update(args)
    if t["method"] == "DELETE" and not b:
        b = None                      # DELETE 不带请求体，避免某些客户端误判
    return request(t["method"], path, body=b, query=query)


def parse_value(v):
    if v == "@-":
        return sys.stdin.read()
    if v.startswith("@") and len(v) > 1:
        try:
            with open(v[1:], "r", encoding="utf-8") as f:
                return f.read()
        except OSError as e:
            raise ValueError("读文件失败 %s: %s" % (v[1:], e))
    if isinstance(v, str):
        s = v.strip()
        if s and s[0] in "[{":
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                pass
        if s in ("true", "false"):
            return s == "true"
        if s and s.lstrip("-").isdigit():
            return int(s)
    return v


def script_of(a):
    """--id 从草稿取文案；--file / --stdin / --text 直接给文案。"""
    if a.id:
        d = request("GET", "/api/drafts/" + urllib.parse.quote(a.id, safe=""))
        if d.get("error"):
            raise ValueError(d["error"])
        return d.get("script") or ""
    if a.file:
        with open(a.file, "r", encoding="utf-8") as f:
            return f.read()
    if a.stdin:
        return sys.stdin.read()
    return a.text or ""


def apply_content(did, fields, cover=None):
    import core
    allowed = {"title","script","tts_text","big_title","small_title","long_title",
               "short_title","topics","subtitle_lines","notes"}
    if not isinstance(fields, dict) or (not fields and not cover):
        raise ValueError("请提供草稿字段或封面")
    for k,v in fields.items():
        if k not in allowed:
            raise ValueError("不支持的字段 "+k)
        if k in ("topics","subtitle_lines"):
            if not isinstance(v,list) or not all(isinstance(t,str) for t in v):
                raise ValueError(k+" 需要字符串数组")
        elif not isinstance(v,str):
            raise ValueError(k+" 需要字符串")
    if "topics" in fields and core.clean_topics(fields["topics"]) != fields["topics"]:
        raise ValueError("话题请用不重复的纯文字或数字，每项最多8字，最多8项")
    if "short_title" in fields and core.clean_short_title(fields["short_title"]) != fields["short_title"]:
        raise ValueError("短标题最多10字，无标点")
    if cover:
        path = Path(cover)
        image = path.read_bytes()
        if not (path.suffix.lower() in (".png",".jpg",".jpeg",".webp") and
                (image.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8\xff")) or image[8:12]==b"WEBP")):
            raise ValueError("需要 PNG、JPEG 或 WebP 图片")
    draft = request("GET","/api/drafts/"+urllib.parse.quote(did,safe="")) if did else request("POST","/api/drafts",{})
    if not draft.get("id"):
        return draft
    did = draft["id"]
    if cover:
        upload = request("POST","/news/upload",image,{"id":did,"name":path.name})
        if not upload.get("file"):
            return dict(upload,ok=False,id=did)
        fields.update(cover_file=upload["file"],cover_name=path.name)
    if "title" in fields:
        fields["title_auto"]=False
    if "topics" in fields:
        fields["topics_edited"]=True
    if "subtitle_lines" in fields:
        fields["subtitle_ver"]=core.SUBTITLE_RULE_VER
    if "tts_text" in fields:
        fields["tts_user_edited"]=True
    if {"script","tts_text","subtitle_lines"} & fields.keys():
        fields["ui_state"]={"step":0}
    if {"script","tts_text"} & fields.keys():
        fields["voice_confirmed_text"]=""
    fields["_agent_apply"]=True
    fields["agent_revision"]=draft.get("agent_revision")
    return request("POST","/api/drafts/"+did,fields)


def main():
    ap = argparse.ArgumentParser(description="TOMOAI 自动化剪辑工作台 CLI")
    ap.add_argument("--compact", action="store_true", help="输出单行 JSON")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("tools", help="列出全部能力（name / method / path / 参数）")
    sub.add_parser("health", help="服务健康检查")
    sub.add_parser("config", help="读取配置")
    sub.add_parser("drafts", help="列出草稿箱")
    sub.add_parser("kb-status", help="Obsidian 知识库接通状态")

    p = sub.add_parser("get", help="读取一期草稿"); p.add_argument("id")
    p = sub.add_parser("apply", help="从 JSON 新建或增量更新草稿，不调用模型")
    p.add_argument("--file", required=True, help="UTF-8 JSON 文件，- 表示标准输入")
    p.add_argument("--id")
    p.add_argument("--cover")
    p = sub.add_parser("cover", help="导入已有封面")
    p.add_argument("id")
    p.add_argument("cover")
    p = sub.add_parser("cover-prompt", help="按本地模板拼接封面提示词")
    p.add_argument("id")
    p = sub.add_parser("new", help="新建空草稿")
    p = sub.add_parser("delete", help="归档移除一期草稿"); p.add_argument("id")
    p = sub.add_parser("status", help="标记已发布 / 撤回编辑中")
    p.add_argument("id"); p.add_argument("value", choices=["published", "editing"])
    p = sub.add_parser("set", help="增量改草稿字段：key=value，值支持 @文件")
    p.add_argument("id"); p.add_argument("pairs", nargs="+")
    p = sub.add_parser("call", help="按能力名调用任意接口：name key=value ...")
    p.add_argument("name"); p.add_argument("pairs", nargs="*")
    p = sub.add_parser("raw", help="直接打 HTTP：METHOD /api/path [json body]")
    p.add_argument("method"); p.add_argument("path"); p.add_argument("body", nargs="?")

    for name, help_txt in [("analyze", "跑规则分析"), ("titles", "AI 出标题"),
                          ("subtitles", "AI 字幕四道工序"), ("pack", "拼发布包"),
                          ("voice-start", "启动配音合成"), ("voice-status", "查配音状态"),
                          ("inject", "生成剪映草稿（默认 dry-run）")]:
        p = sub.add_parser(name, help=help_txt)
        p.add_argument("--id", help="从草稿取文案")
        p.add_argument("--file", help="从文件取文案")
        p.add_argument("--stdin", action="store_true", help="从 stdin 取文案")
        p.add_argument("--text", help="直接给文案")
        if name == "inject":
            p.add_argument("--real", action="store_true", help="真实写入剪映草稿目录")

    p = sub.add_parser("kb-list", help="列出知识库笔记"); p.add_argument("--subdir", default="")
    p.add_argument("--limit", default="60")
    p = sub.add_parser("kb-search", help="搜知识库"); p.add_argument("q")
    p.add_argument("--limit", default="20")
    p = sub.add_parser("kb-read", help="读单篇笔记全文"); p.add_argument("path")
    p = sub.add_parser("kb-write", help="归档成稿回 Obsidian（需先打开开关）")
    p.add_argument("--title", required=True); p.add_argument("--file")
    p.add_argument("--stdin", action="store_true"); p.add_argument("--text", default="")

    # --compact 允许写在任意位置（命令前 / 命令后），对其他 agent 更省心
    argv = sys.argv[1:]
    compact = "--compact" in argv
    a = ap.parse_args([x for x in argv if x != "--compact"])
    a.compact = compact
    if not a.cmd:
        ap.print_help()
        return 0

    try:
        if a.cmd == "tools":
            out = request("GET", "/api/tools")
        elif a.cmd == "health":
            out = request("GET", "/api/health")
        elif a.cmd == "config":
            out = request("GET", "/api/config")
        elif a.cmd == "drafts":
            out = request("GET", "/api/drafts")
        elif a.cmd == "kb-status":
            out = request("GET", "/api/kb/status")
        elif a.cmd == "get":
            out = request("GET", "/api/drafts/" + urllib.parse.quote(a.id, safe=""))
        elif a.cmd == "apply":
            raw = sys.stdin.read() if a.file=="-" else Path(a.file).read_text("utf-8-sig")
            out = apply_content(a.id,json.loads(raw),a.cover)
        elif a.cmd == "cover":
            out = apply_content(a.id,{},a.cover)
        elif a.cmd == "cover-prompt":
            draft=request("GET","/api/drafts/"+urllib.parse.quote(a.id,safe=""))
            if not draft.get("id"):
                raise ValueError(draft.get("error","草稿不存在"))
            tpl=(request("GET","/api/config").get("cover_prompt") or "根据下面的文案，帮我生成一份短视频的封面").strip()
            script=draft.get("script","")
            out={"id":a.id,"prompt":tpl.replace("{script}",script,1) if "{script}" in tpl else (tpl+"\n\n" if tpl else "")+script}
        elif a.cmd == "new":
            out = request("POST", "/api/drafts", body={})
        elif a.cmd == "delete":
            out = request("DELETE", "/api/drafts/" + urllib.parse.quote(a.id, safe=""))
        elif a.cmd == "status":
            out = call_tool("set_status", {"id": a.id, "status": a.value})
        elif a.cmd == "set":
            out = call_tool("update_draft",
                            dict({"id": a.id},
                                 **{k: parse_value(v) for k, v in
                                    (x.split("=", 1) for x in a.pairs if "=" in x)}))
        elif a.cmd == "call":
            out = call_tool(a.name,
                            {k: parse_value(v) for k, v in
                             (x.split("=", 1) for x in a.pairs if "=" in x)})
        elif a.cmd == "raw":
            body = json.loads(a.body) if a.body else None
            out = request(a.method.upper(), a.path, body=body)
        elif a.cmd == "kb-list":
            out = call_tool("kb_list", {"subdir": a.subdir, "limit": a.limit})
        elif a.cmd == "kb-search":
            out = call_tool("kb_search", {"q": a.q, "limit": a.limit})
        elif a.cmd == "kb-read":
            out = call_tool("kb_read", {"path": a.path})
        elif a.cmd == "kb-write":
            txt = a.text
            if a.file:
                with open(a.file, "r", encoding="utf-8") as f:
                    txt = f.read()
            elif a.stdin:
                txt = sys.stdin.read()
            out = call_tool("kb_write", {"title": a.title, "text": txt})
        elif a.cmd == "voice-status":
            out = call_tool("voice_status", {"id": a.id} if a.id else {})
        elif a.cmd == "pack":
            out = call_tool("publish_pack", {"id": a.id} if a.id else {})
        elif a.cmd == "inject":
            d = request("GET", "/api/drafts/" + urllib.parse.quote(a.id or "", safe=""))
            args = {"id": a.id, "draft_name": d.get("title") or a.id,
                    "title": d.get("big_title") or "", "subtitle": d.get("small_title") or "",
                    "subtitles": d.get("subtitle_lines") or [],
                    "voice_path": d.get("voice_path") or "",
                    "voice_dur": d.get("voice_dur") or 0}
            if a.real:
                args.update({"mode": "real", "confirm": True})
            out = call_tool("template_inject", args)
        else:
            s = script_of(a)
            if a.cmd == "analyze":
                out = call_tool("analyze", {"script": s})
            elif a.cmd == "titles":
                out = call_tool("title_ai", {"script": s})
            elif a.cmd == "subtitles":
                out = call_tool("subtitle_ai", {"script": s})
            elif a.cmd == "voice-start":
                # 给 --id 时优先用草稿里已校对的配音稿，而不是原文
                tts = s
                if a.id:
                    d = request("GET", "/api/drafts/" + urllib.parse.quote(a.id, safe=""))
                    tts = d.get("tts_text") or s
                out = call_tool("voice_start", {"id": a.id or "adhoc", "tts_text": tts})
            else:
                out = {"ok": False, "error": "未实现：" + a.cmd}
    except Exception as e:
        out = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}

    print(json.dumps(out, ensure_ascii=False, indent=None if a.compact else 2))
    bad = (out.get("ok") is False or out.get("error")) if isinstance(out, dict) else False
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
