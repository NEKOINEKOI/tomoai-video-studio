# -*- coding: utf-8 -*-
"""视频号发布页自动化：持久化登录 + 填文案，不点发布。

由 server.py 以独立进程启动，浏览器窗口留在前台给用户检查。
状态写 data/channel_state.json，前端轮询即可。
"""
import json
import os
import sys
import time
import traceback
import re

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
PROFILE_DIR = os.path.join(DATA, "channel_browser_profile")
STATE_PATH = os.path.join(DATA, "channel_state.json")
LOGIN_URL = "https://channels.weixin.qq.com/login.html"
POST_URL = "https://channels.weixin.qq.com/platform/post/create"


def write_state(state, **kw):
    d = {"state": state, "ts": time.strftime("%H:%M:%S")}
    d.update(kw)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, STATE_PATH)
    try:
        with open(os.path.join(DATA, "channel_trace.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (d["ts"], json.dumps(d, ensure_ascii=False)[:300]))
    except Exception:
        pass


INPUT_PATH = os.path.join(DATA, "channel_input.json")


def read_input():
    """参数走临时文件，不用 stdin：服务是 pythonw.exe，管道输入会永久阻塞。"""
    try:
        with open(INPUT_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _is_login_page(page):
    try:
        u = (page.url or "").lower()
        return "login" in u or "passport" in u
    except Exception:
        return False


def _dom_snapshot(page, limit=30000):
    try:
        frames = []
        frame_js = """() => {
          const out=[];
          document.querySelectorAll('input,textarea,[contenteditable="true"],[class*=editor],[class*=input]').forEach(e=>{
            const r=e.getBoundingClientRect(); if(!r.width&&!r.height) return;
            out.push({tag:e.tagName, ph:e.getAttribute('placeholder')||'',
              cls:(e.className||'').toString().slice(0,70), id:e.id||'',
              ce:e.getAttribute('contenteditable')||'', x:Math.round(r.x),y:Math.round(r.y),
              w:Math.round(r.width),h:Math.round(r.height)});
          });
          return out.slice(0,60);
        }"""
        for f in page.frames:
            try:
                frames.append({"url": (f.url or "")[:120],
                               "els": f.evaluate(frame_js)})
            except Exception as e:
                frames.append({"url": (f.url or "")[:120], "error": str(e)[:60]})
        js = """() => {
          const out=[];
          const els=document.querySelectorAll('input,textarea,[contenteditable="true"],button');
          for(const e of els){
            const r=e.getBoundingClientRect();
            if(r.width===0&&r.height===0) continue;
            out.push({tag:e.tagName, type:e.getAttribute('type')||'',
              ph:e.getAttribute('placeholder')||'', cls:(e.className||'').toString().slice(0,120),
              id:e.id||'', ce:e.getAttribute('contenteditable')||'',
              txt:(e.innerText||'').slice(0,60), x:Math.round(r.x), y:Math.round(r.y)});
          }
          return out.slice(0,120);
        }"""
        target_js = """() => {
          const kws=['位置','添加到合集','声明原创','视频标注'];
          const out=[];
          for(const kw of kws){
            const all=[...document.querySelectorAll('*')];
            const leaves=all.filter(e=>e.children.length===0 && (e.textContent||'').trim()===kw);
            for(const e of leaves.slice(0,2)){
              let box=e;
              // 向上找到最近的表单项容器，只输出这一行的结构，避免整页 HTML 淹没诊断
              for(let i=0;i<6 && box.parentElement;i++){
                const c=(box.className||'').toString();
                if(c.includes('form-item')||c.includes('declare')||c.includes('dialog')) break;
                box=box.parentElement;
              }
              const r=box.getBoundingClientRect();
              out.push({kw:kw, x:Math.round(r.x), y:Math.round(r.y),
                        html:box.outerHTML.slice(0,2200)});
            }
          }
          return out;
        }"""
        targets = []
        for f in page.frames:
            try:
                t = f.evaluate(target_js)
                if t:
                    targets.append({"url": (f.url or "")[:100], "items": t})
            except Exception:
                pass
        res = {"frames": frames, "targets": targets, "url": page.url,
               "title": page.title(), "els": page.evaluate(js)}
        try:
            res["body_text"] = page.evaluate("()=>document.body.innerText.slice(0,600)")
        except Exception:
            pass
        return json.dumps(res, ensure_ascii=False)[:limit]
    except Exception as e:
        return "snapshot error: %s" % e


def apply_options(page):
    """设置发布页固定选项：位置、合集、原创声明、视频标注。全部可回读。

    SPA 会在填完正文后重新导航 iframe，缓存的 frame 引用会失效。
    所以每次操作都重新扫描当前 page.frames，绝不持有旧引用。
    """
    res = {"location": None, "album": None, "original": None, "mark": None,
           "verify": {}, "diagnostics": ""}

    def loc(sel):
        """在当前所有 frame 里找选择器，返回第一个命中的 locator；找不到返回 None。"""
        for f in page.frames:
            try:
                l = f.locator(sel)
                if l.count() > 0:
                    return l
            except Exception:
                continue
        return None

    def click_text(text, selector=None):
        """在当前所有 frame 里找可见文本并点击，从最内层往下试。"""
        for f in page.frames:
            try:
                l = (f.locator(selector).filter(has_text=text) if selector
                     else f.get_by_text(text, exact=True))
                n = l.count()
                for i in range(n - 1, -1, -1):
                    try:
                        if l.nth(i).is_visible():
                            l.nth(i).click(timeout=3000)
                            return True
                    except Exception:
                        continue
            except Exception:
                continue
        return False

    # 等下半页控件出现（位置/合集/标注比正文框晚渲染，且 frame 可能重建）
    for _ in range(20):
        if loc(".post-album-wrap"):
            break
        time.sleep(1)
    time.sleep(1)

    # 1) 位置 → 不显示位置
    try:
        d = loc(".position-display")
        if d and d.first.is_visible():
            d.first.click(timeout=3000)
            time.sleep(0.5)
            if click_text("不显示位置"):
                res["location"] = "不显示位置"
            else:
                res["diagnostics"] += "位置选项未找到;"
        else:
            res["diagnostics"] += "位置控件未找到;"
    except Exception as e:
        res["diagnostics"] += "位置:%s;" % str(e)[:60]

    # 2) 添加到合集 → AI最前沿
    try:
        d = loc(".post-album-display-wrap")
        if d and d.first.is_visible():
            d.first.click(timeout=3000)
            time.sleep(0.8)
            opts = None
            for f in page.frames:
                try:
                    o = f.locator(".post-album-wrap .option-item")
                    if o.count() > 0:
                        opts = o
                        break
                except Exception:
                    continue
            hit = False
            if opts:
                for i in range(opts.count()):
                    try:
                        nm = opts.nth(i).inner_text(timeout=2000) or ""
                        if "AI最前沿" in nm:
                            opts.nth(i).click(timeout=3000)
                            hit = True
                            break
                    except Exception:
                        continue
            if hit:
                res["album"] = "AI最前沿"
            else:
                res["diagnostics"] += "合集选项未找到;"
        else:
            res["diagnostics"] += "合集控件未找到;"
    except Exception as e:
        res["diagnostics"] += "合集:%s;" % str(e)[:60]

    # 3) 原创声明可能涉及用户确认协议，只回读，不替用户勾选或同意。
    try:
        cb = loc(".declare-original-checkbox input.ant-checkbox-input")
        if cb:
            res["original"] = "已勾选" if cb.first.is_checked() else "请手动确认"
        else:
            res["diagnostics"] += "原创勾选框未找到;"
    except Exception as e:
        res["diagnostics"] += "原创:%s;" % str(e)[:60]

    # 4) 视频标注 → 含AI生成内容
    try:
        d = loc(".mark-tag-select .select-display")
        if d and d.first.is_visible():
            d.first.click(timeout=3000)
            time.sleep(0.4)
            if click_text("含AI生成内容", ".mark-tag-option"):
                res["mark"] = "含AI生成内容"
            else:
                res["diagnostics"] += "视频标注选项未找到;"
        else:
            res["diagnostics"] += "视频标注控件未找到;"
    except Exception as e:
        res["diagnostics"] += "视频标注:%s;" % str(e)[:60]

    # 回读验证：确认界面真的显示成目标值
    try:
        def txt(sel):
            l = loc(sel)
            return (l.first.inner_text(timeout=2000) or "").strip() if l else ""
        cbs = loc(".declare-original-checkbox input.ant-checkbox-input")
        res["verify"] = {
            "location": txt(".position-display .location-name"),
            "album": txt(".post-album-display-wrap .display-text"),
            "original_checked": cbs.first.is_checked() if cbs else None,
            "mark": txt(".mark-tag-select .select-display"),
        }
    except Exception as e:
        res["diagnostics"] += "回读:%s;" % str(e)[:60]
    return res


def wait_form_ready(page, timeout=90):
    """等发布表单的两个输入框真正渲染出来。

    关键：发布表单在跨域 iframe（micro/content/post/create）里，SPA 异步挂载，
    主页面 wait_for_selector 等的是空壳，40s 一到就放弃，实际 iframe 可能才刚起来。
    这里直接轮询所有 frame，正文框和短标题框都可见才算就绪，避免「填的时候框还没出现」。
    """
    deadline = time.time() + timeout
    seen = ""
    while time.time() < deadline:
        body_ok = short_ok = False
        for f in page.frames:
            try:
                js = """() => {
                  const ed=[...document.querySelectorAll('.input-editor,[contenteditable="true"],textarea')]
                    .some(e=>{const r=e.getBoundingClientRect();return r.width>100&&r.height>20;});
                  const sh=[...document.querySelectorAll('input')]
                    .some(e=>{const r=e.getBoundingClientRect();
                      const ph=e.getAttribute('placeholder')||'';
                      return r.width>50&&r.height>15&&ph.includes('短标题');});
                  return {body:ed,short:sh};
                }"""
                v = f.evaluate(js)
                body_ok = body_ok or bool(v.get("body"))
                short_ok = short_ok or bool(v.get("short"))
            except Exception:
                continue
        seen = "正文框%s/短标题框%s" % ("有" if body_ok else "无", "有" if short_ok else "无")
        if body_ok and short_ok:
            time.sleep(1)  # 再稳一拍，等 SPA 把编辑器内部 contenteditable 建好
            return {"ok": True, "detail": seen}
        time.sleep(1)
    return {"ok": False, "detail": "等待 %ds 后仍缺输入框（%s）" % (timeout, seen)}


def fill_form(page, body, short):
    """填正文和短标题。选择器按候选逐个试，找不到就返回诊断信息。"""
    found = {"body": None, "short": None, "diagnostics": ""}

    # 正文：视频号描述框是 contenteditable，也可能退化成 textarea
    body_js = """(txt) => {
      const cands=[];
      // 视频号正文框是自定义富文本 div.input-editor，里面才有 contenteditable
      document.querySelectorAll('.input-editor').forEach(e=>cands.push(e));
      document.querySelectorAll('[contenteditable="true"]').forEach(e=>cands.push(e));
      document.querySelectorAll('textarea').forEach(e=>cands.push(e));
      const phWords=['描述','作品描述','正文','说点什么'];
      cands.sort((a,b)=>{
        const ra=a.getBoundingClientRect(), rb=b.getBoundingClientRect();
        // 大面积可编辑区优先：正文编辑器通常高 100px 以上，短标题只有一行
        const sa=(ra.height>90?1000:0)+(phWords.some(w=>(a.getAttribute('placeholder')||'').includes(w))?500:0)+ra.height;
        const sb=(rb.height>90?1000:0)+(phWords.some(w=>(b.getAttribute('placeholder')||'').includes(w))?500:0)+rb.height;
        return sb-sa;
      });
      for(const e of cands){
        const r=e.getBoundingClientRect();
        if(r.width<100||r.height<20) continue;
        if(!(e.classList && e.classList.contains('input-editor')) && r.height<60) continue;  // 排除单行短标题框
        if(e.classList && e.classList.contains('input-editor')){
          // 自定义富文本：优先找内部 contenteditable，否则点一下让组件自己建可编辑区
          let inner=e.querySelector('[contenteditable="true"]') || e.querySelector('[contenteditable]');
          if(!inner){
            e.click();
            inner=e.querySelector('[contenteditable="true"]') || e.querySelector('[contenteditable]');
          }
          if(inner){
            inner.focus(); inner.innerText=txt;
            inner.dispatchEvent(new InputEvent('input',{bubbles:true,data:txt}));
            return 'input-editor>contenteditable:'+(inner.className||'').toString().slice(0,50);
          }
          // 退路：直接塞文本节点，富文本组件一般会监听 DOM 变化
          e.innerText=txt;
          e.dispatchEvent(new InputEvent('input',{bubbles:true,data:txt}));
          return 'input-editor>innerText';
        }
        if(e.getAttribute('contenteditable')==='true'){
          e.focus(); e.innerText=txt;
          e.dispatchEvent(new InputEvent('input',{bubbles:true,data:txt}));
          return 'contenteditable(h='+Math.round(r.height)+'):'+(e.className||'').toString().slice(0,60);
        }
        e.focus();
        const setter=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value')?.set;
        if(setter) setter.call(e,txt); else e.value=txt;
        e.dispatchEvent(new Event('input',{bubbles:true}));
        e.dispatchEvent(new Event('change',{bubbles:true}));
        return e.tagName+'(h='+Math.round(r.height)+'):'+(e.getAttribute('placeholder')||e.className||'').toString().slice(0,60);
      }
      return null;
    }"""
    targets = [page] + list(page.frames)
    try:
        for fr in targets:
            try:
                r = fr.evaluate(body_js, body or "")
            except Exception:
                continue
            if r:
                found["body"] = ("%s @ %s" % (r, (fr.url or "main")[:60]))
                break
    except Exception as e:
        found["diagnostics"] += "body: %s; " % e

    short_js = """(txt) => {
      if(!txt) return 'skip';
      const cands=[];
      document.querySelectorAll('input').forEach(e=>cands.push(e));
      document.querySelectorAll('[contenteditable="true"]').forEach(e=>cands.push(e));
      const words=['短标题'];
      for(const e of cands){
        const label=(e.getAttribute('placeholder')||'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.closest('label')?.innerText||'');
        if(!words.some(w=>label.toLowerCase().includes(w.toLowerCase()))) continue;
        const r=e.getBoundingClientRect();
        if(r.width<50||r.height<15) continue;
        if(e.getAttribute('contenteditable')==='true') continue;  // 短标题是单行 input
        if(e.getAttribute('contenteditable')==='true'){
          e.focus(); e.innerText=txt;
          e.dispatchEvent(new InputEvent('input',{bubbles:true,data:txt}));
          return 'contenteditable:'+(e.className||'').toString().slice(0,60);
        }
        e.focus();
        const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value')?.set;
        if(setter) setter.call(e,txt); else e.value=txt;
        e.dispatchEvent(new Event('input',{bubbles:true}));
        e.dispatchEvent(new Event('change',{bubbles:true}));
        return e.tagName+':'+(e.getAttribute('placeholder')||e.className||'').toString().slice(0,60);
      }
      return null;
    }"""
    try:
        for fr in targets:
            try:
                r = fr.evaluate(short_js, short or "")
            except Exception:
                continue
            if r:
                found["short"] = ("%s @ %s" % (r, (fr.url or "main")[:60]))
                break
    except Exception as e:
        found["diagnostics"] += "short: %s; " % e

    if not found["body"]:
        found["diagnostics"] += "正文框没找到;"
    if found["short"] is None:
        found["diagnostics"] += "短标题框没找到;"

    # 回读验证：填完立刻读回来，确认文本真在框里，避免「脚本以为填了」的假成功
    verify_js = """() => {
      const body=(document.querySelector('.input-editor')?.innerText||'').trim();
      const inputs=[...document.querySelectorAll('input')];
      const s=inputs.find(e=>(e.getAttribute('placeholder')||'').includes('短标题'));
      return {body:body.slice(0,300), short:(s?.value||'').slice(0,100)};
    }"""
    for fr in targets:
        try:
            v = fr.evaluate(verify_js)
            if v and (v.get("body") or v.get("short")):
                found["verify"] = v
                if body and body[:20] not in (v.get("body") or ""):
                    found["diagnostics"] += "正文回读不一致;"
                if short and short not in (v.get("short") or ""):
                    found["diagnostics"] += "短标题回读不一致;"
                break
        except Exception:
            continue
    return found


def trigger_topic_parse(page, body):
    """用真实键盘把正文整个打进描述框，触发视频号把 #话题 解析成蓝色话题标签。
    纯 JS 写 innerText 不触发组件状态更新，平台不认；真实输入才会重新解析整行。"""
    res = {"ok": False, "detail": "", "tags": 0, "html": ""}
    try:
        for f in [page] + list(page.frames):
            try:
                ed = f.locator(".input-editor")
                if not ed.count() or not ed.first.is_visible():
                    continue
                # input-editor 自己就是 contenteditable，直接点它（不要在内部找子元素）
                res["html"] = (ed.first.evaluate("e=>e.outerHTML") or "")[:1200]
                ed.first.click(timeout=3000)
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                page.keyboard.type(body, delay=15)   # 真实键盘逐字输入
                time.sleep(1.2)
                # 真实键盘输入后，视频号会把 #话题 解析成蓝色标签；着色不在可查询的
                # span/a 节点上，DOM 计数读不到，靠 channel_desc.png 截图肉眼/像素确认。
                res["ok"] = True
                res["detail"] = "已用真实键盘重打正文 %d 字（话题解析需可信输入事件）" % len(body)
                break
            except Exception as e:
                res["detail"] += "frame:%s; " % str(e)[:50]
                continue
    except Exception as e:
        res["detail"] = str(e)[:100]
    return res


def upload_media(page, path, kind, timeout=30):
    """Only use an unambiguous input that explicitly accepts this media type."""
    if not path or not os.path.isfile(path):
        return "文件不存在"
    deadline = time.time() + timeout
    while time.time() < deadline:
        candidates = []
        for frame in page.frames:
            try:
                inputs = frame.locator('input[type="file"]')
                for i in range(inputs.count()):
                    item = inputs.nth(i)
                    accept = (item.get_attribute("accept") or "").lower()
                    tokens = ("video/", ".mp4") if kind == "video" else ("image/", ".jpg", ".jpeg", ".png", ".webp")
                    if any(token in accept for token in tokens):
                        candidates.append(item)
            except Exception:
                continue
        if len(candidates) == 1:
            try:
                candidates[0].set_input_files(path, timeout=15000)
                return "已选择，需检查上传结果"
            except Exception as e:
                return "选择失败：" + str(e)[:100]
        if len(candidates) > 1:
            return "存在多个上传入口，请手动选择"
        time.sleep(1)
    return "未找到上传入口，请手动上传"


def has_video_upload(page):
    for frame in page.frames:
        try:
            inputs=frame.locator('input[type="file"]')
            for i in range(inputs.count()):
                accept=(inputs.nth(i).get_attribute('accept') or '').lower()
                if 'video/' in accept or '.mp4' in accept: return True
        except Exception: pass
    return False


def logged_page(ctx):
    for candidate in reversed(ctx.pages):
        try:
            if candidate.is_closed(): continue
            u=(candidate.url or '').lower()
            if not u.startswith(('https://channels.weixin.qq.com/', 'https://channels.weixin.qq.com:443/')): continue
            if not _is_login_page(candidate) or has_video_upload(candidate): return candidate
        except Exception: pass
    return None


def visible_text(page, texts):
    """查找真实可见的明确操作项，重新扫描 iframe，避免引用旧页面。"""
    for frame in page.frames:
        for text in texts:
            try:
                items=frame.get_by_text(text,exact=True)
                for i in range(items.count()-1,-1,-1):
                    item=items.nth(i)
                    if item.is_visible(): return item
            except Exception:
                continue
    return None


def wait_video_uploaded(page, timeout=600):
    """只有上传进度结束并出现可编辑封面或明确成功状态，才进入封面步骤。"""
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if page.is_closed(): return {'ok':False,'detail':'发布窗口已关闭'}
        error=visible_text(page,['上传失败','视频上传失败','重新上传'])
        # “重新上传”也可能是成功后的替换入口，只有明确失败文本才算失败。
        if error:
            try:
                if '失败' in error.inner_text(timeout=1000): return {'ok':False,'detail':'视频上传失败，请在发布页检查'}
            except Exception: pass
        busy=False
        for frame in page.frames:
            try:
                v=frame.evaluate("""() => {
                  const visible=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0};
                  return [...document.querySelectorAll('[role=progressbar],.ant-progress,.weui-desktop-progress')]
                    .some(e=>visible(e)&&!e.classList.contains('ant-progress-status-success')) ||
                    [...document.querySelectorAll('span,div,p')].some(e=>e.children.length===0&&visible(e)&&/^(正在上传|上传中)(?:[\\s.。…]|$)/.test((e.textContent||'').trim()));
                }""")
                busy=busy or bool(v)
            except Exception: pass
        ready=visible_text(page,['编辑封面','修改封面','设置封面','选择封面','更换封面','上传成功','视频上传成功'])
        if ready and not busy: return {'ok':True,'detail':'视频上传完成，已出现封面或成功状态'}
        time.sleep(1)
    return {'ok':False,'detail':'未能确认视频上传完成，请在发布页检查进度'}


def cover_images(page):
    """只取封面区域图片地址，用于比较上传前后的预览，不记录地址内容。"""
    result=[]
    for frame in page.frames:
        try:
            result.extend(frame.evaluate("""() => [...document.querySelectorAll('[class*="cover"] img,[class*="Cover"] img')]
              .map(e=>e.currentSrc||e.src||'').filter(Boolean)"""))
        except Exception: pass
    return set(result)


def cover_dialog_visible(page):
    for frame in page.frames:
        try:
            dialogs=frame.locator('[role="dialog"],.ant-modal,.weui-desktop-dialog__wrp')
            for i in range(dialogs.count()):
                dialog=dialogs.nth(i)
                if dialog.is_visible() and any(x in dialog.inner_text(timeout=1000) for x in ('封面','裁剪','图片')):
                    return True
        except Exception: pass
    return False


def upload_cover_after_video(page, path, timeout=120):
    if not path or not os.path.isfile(path): return '文件不存在'
    before=cover_images(page)
    trigger=visible_text(page,['编辑封面','修改封面','设置封面','选择封面','更换封面'])
    if not trigger: return '未找到封面编辑入口，请手动设置'
    try: trigger.click(timeout=5000)
    except Exception: return '无法打开封面编辑，请手动设置'
    result=upload_media(page,path,'image',timeout=4)
    if not result.startswith('已选择'):
        choose=visible_text(page,['上传封面','上传图片','本地上传','选择图片'])
        if choose:
            try: choose.click(timeout=5000)
            except Exception: pass
            result=upload_media(page,path,'image',timeout=8)
    if not result.startswith('已选择'): return result
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if page.is_closed(): return '发布窗口已关闭'
        for frame in page.frames:
            try:
                dialogs=frame.locator('[role="dialog"],.ant-modal,.weui-desktop-dialog__wrp')
                for i in range(dialogs.count()):
                    dialog=dialogs.nth(i)
                    if not dialog.is_visible(): continue
                    text=dialog.inner_text(timeout=1000)
                    if not any(x in text for x in ('封面','裁剪','图片')) or any(x in text for x in ('原创权益','协议')): continue
                    for name in ('完成','确定','保存'):
                        button=dialog.get_by_role('button',name=name,exact=True)
                        if button.count()==1 and button.first.is_visible() and button.first.is_enabled():
                            button.first.click(timeout=3000);break
            except Exception: pass
        after=cover_images(page)
        if after-before and not cover_dialog_visible(page):
            return '已更新封面预览，请人工复核'
        time.sleep(1)
    return '已选择封面，但未确认上传结果，请在发布页检查'


def verify_titles(page, body, short):
    """操作完成后重新取当前 iframe 的内容，不把写入动作当作成功。"""
    out={'body_ok':not bool(body),'short_ok':not bool(short)}
    norm=lambda s: re.sub(r'\s+','',str(s or ''))
    for frame in page.frames:
        try:
            value=frame.evaluate("""() => {
              const e=document.querySelector('.input-editor,[contenteditable="true"],textarea');
              const s=[...document.querySelectorAll('input')].find(x=>(x.placeholder||'').includes('短标题'));
              return {body:e?(e.value||e.innerText||''):'',short:s?s.value:''};
            }""")
            if body and norm(body)==norm(value.get('body')): out['body_ok']=True
            if short and short==value.get('short'): out['short_ok']=True
        except Exception: pass
    return out


def main():
    args = read_input()
    body = str(args.get("body") or "")
    short = str(args.get("short") or "")
    video = str(args.get("video") or "")
    cover = str(args.get("cover") or "")
    try:
        with open(os.path.join(DATA, "channel_trace.log"), "a", encoding="utf-8") as f:
            f.write("%s MAIN body=%d short=%d\n" % (time.strftime("%H:%M:%S"), len(body), len(short)))
    except Exception:
        pass
    os.makedirs(PROFILE_DIR, exist_ok=True)
    write_state("starting", message="正在启动工作台专用浏览器")

    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        write_state("error", message="Playwright 不可用：%s" % e)
        return

    try:
        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=PROFILE_DIR,
                headless=False,
                viewport={"width": 1360, "height": 900},
                args=["--disable-blink-features=AutomationControlled"],
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(POST_URL, wait_until="domcontentloaded", timeout=60000)
            time.sleep(2)

            if _is_login_page(page):
                write_state("waiting_scan", url=page.url,
                            message="请在弹出的浏览器里扫码登录视频号")
                deadline = time.time() + 300
                target=None
                while time.time() < deadline:
                    time.sleep(2)
                    target=logged_page(ctx)
                    if target:
                        page=target
                        break
                    if not ctx.pages:
                        write_state('error',message='发布窗口已关闭，请重新打开并登录')
                        return
                if not target:
                    write_state("error", message="登录等待超时（5 分钟），请重试")
                    return

            if '/post/create' not in (page.url or '') and not has_video_upload(page):
                write_state('filling',message='登录成功，正在打开视频发布页面')
                page.goto(POST_URL,wait_until='domcontentloaded',timeout=60000)
                if _is_login_page(page):
                    write_state('error',message='登录后未能进入发布页面，请检查账号并重试')
                    return

            # SPA 异步渲染 + 跨域 iframe：主页面 wait_for_selector 等不到真实表单，
            # 必须轮询所有 frame 等输入框真的出现，否则填的时候框还没挂载 → 全空。
            write_state("filling", url=page.url, message="正在上传成片并等待发布表单")
            video_result = upload_media(page, video, "video")
            ready={'ok':False,'detail':''}; r={};opts={};nudge={};cover_result='等待视频上传完成';title_verify={}
            video_ok=False
            if video_result.startswith('已选择'):
                write_state('filling',url=page.url,video_upload='上传中',message='已选择成片，正在等待视频上传完成')
                time.sleep(1)
                uploaded=wait_video_uploaded(page)
                video_ok=uploaded['ok'];video_result=uploaded['detail']
            if video_ok:
                write_state('filling',url=page.url,video_upload=video_result,message='视频已上传，正在填写文案')
                ready=wait_form_ready(page,timeout=90)
                r=fill_form(page,body,short)
                if not ready['ok']:
                    r['diagnostics']=ready['detail']+';'+r.get('diagnostics','')
                if body and r.get('body'):nudge=trigger_topic_parse(page,body)
                write_state('filling',url=page.url,video_upload=video_result,message='正在设置视频封面')
                cover_result=upload_cover_after_video(page,cover)
                if ready['ok']:
                    opts=apply_options(page)
                title_verify=verify_titles(page,body,short)
            # 截图留证：直接看描述框真实渲染，不靠脚本回读自证
            try:
                page.screenshot(path=os.path.join(DATA, "channel_shot.png"), full_page=False)
            except Exception:
                pass
            try:
                for f in page.frames:
                    try:
                        ed = f.locator(".input-editor")
                        if ed.count() and ed.first.is_visible():
                            ed.first.screenshot(path=os.path.join(DATA, "channel_desc.png"))
                            break
                    except Exception:
                        continue
            except Exception:
                pass
            ok = (video_ok and cover_result.startswith('已更新封面预览') and
                  title_verify.get('body_ok') and title_verify.get('short_ok'))
            write_state("ready" if ok else "need_fix", url=page.url,
                        video_upload=video_result, cover_upload=cover_result,
                        body_field=r.get("body"), short_field=r.get("short"),
                        verify=title_verify, options=opts,
                        topic_nudge=nudge,
                        diagnostics=(r.get("diagnostics", "") + opts.get("diagnostics", "")),
                        dom=_dom_snapshot(page),
                        message="已填好，请在浏览器里检查后自己点发布"
                        if ok else "部分字段没找到，已保留诊断信息")

            # 浏览器留前台：最多挂 6 小时，用户发布完直接关窗口
            deadline = time.time() + 6 * 3600
            while time.time() < deadline:
                time.sleep(5)
                try:
                    if not ctx.pages:
                        break
                except Exception:
                    break
    except Exception:
        write_state("error", message="自动化失败", trace=traceback.format_exc()[-1500:])


if __name__ == "__main__":
    main()
