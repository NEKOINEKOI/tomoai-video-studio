;(() => {
  const version = "2.0.0"
  const repository = "" // 正式发布前填入 GitHub 的 owner/repo
  const github = "https://github.com/" + (repository || "NEKOINEKOI/tomoai-video-studio")
  const links = [
    ["GitHub", github],
    ["个人主页", ""],
    ["X", ""]
  ]
  const button = document.getElementById("aboutButton")
  if (!button) return
  const style = document.createElement("style")
  style.textContent = `
    #aboutStudio{box-sizing:border-box;position:fixed;inset:0;margin:auto;width:min(484px,94vw);max-height:90vh;
      padding:30px;background:#1c1b25;border:1px solid #39364a;border-radius:20px;color:#f6f3ff;
      box-shadow:0 20px 80px #0006;text-align:center;font:14px/1.6 "Microsoft YaHei",sans-serif}
    #aboutStudio::backdrop{background:#08070daa}
    #aboutStudio .close{position:absolute;top:12px;right:12px;padding:0;width:32px;height:32px;
      background:none;color:#cdc6de;border:none;font-size:20px;cursor:pointer}
    #aboutStudio .identity{display:grid;justify-items:center;gap:12px}
    #aboutStudio .identity img{margin:0;border-radius:0;width:auto;height:18px}
    #aboutStudio .identity img:first-child{width:58px;height:58px}
    #aboutStudio .official{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:16px}
    #aboutStudio .official a,#aboutStudio .official button{font:inherit;color:#eee9ff;background:#292735;border:1px solid #413d53;border-radius:9px;padding:6px 14px;cursor:pointer;margin:0}
    #aboutStudio .official :is(a,button):hover{background:#38314f;text-decoration:none}
    #aboutStudio .official button:disabled{opacity:.6;cursor:default}
    #aboutStudio output{display:block;color:#bda4ff;font-size:13px;margin-top:8px}
    #aboutStudio small{color:#b6b1c6;font-size:13px}
    #aboutStudio figcaption{font-size:13px;color:#cabaff}
    #aboutButton.hasUpdate::after{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:#c4a1ff}
    #aboutStudio h2{font-size:21px;margin:4px 0;font-weight:600;color:inherit}
    #aboutStudio .codes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:18px 0}
    #aboutStudio figure{margin:0;min-width:0}
    #aboutStudio .codes a{background:white;display:grid;place-items:center;border-radius:10px;overflow:hidden;margin:0 0 9px;aspect-ratio:3/4}
    #aboutStudio figure img{display:block;width:100%;height:100%;object-fit:contain;min-height:0;margin:0;border-radius:8px}
    #aboutStudio a{color:#c6adff;text-decoration:none;margin:0 6px}
    #aboutStudio figure a{display:block;margin:0}
    #aboutStudio a:hover{text-decoration:underline}
    #aboutStudio p{margin:18px 0 0;padding-top:16px;border-top:1px solid #373343;color:#ccc5da;font-size:13px}`
  document.head.append(style)
  const dialog = document.createElement("dialog")
  dialog.id = "aboutStudio"
  dialog.setAttribute("aria-labelledby","aboutHeading")
  dialog.innerHTML = `<button class="close" aria-label="关闭" autofocus>×</button>
    <div class="identity"><img src="/tomo.svg" height="58" alt=""><img src="/tomoai.svg" height="18" alt="TOMOAI"></div>
    <h2 id="aboutHeading">自动化剪辑工作台</h2>
    <small>v${version}　·　创建者 <a target="_blank" rel="noopener noreferrer" href="https://github.com/NEKOINEKOI">智井</a></small>
    <div class="official"><button class="check">检查更新</button></div>
    <output aria-live="polite"></output>
    <div class="codes"><figure><a href="/wechat-public-account.png" target="_blank" rel="noopener noreferrer"><img src="/wechat-public-account.png" alt="智井AI 公众号二维码"></a>
    <figcaption>微信公众号 · 智井AI</figcaption></figure>
    <figure><a href="/video-channel.png" target="_blank" rel="noopener noreferrer"><img src="/video-channel.png" alt="视频号二维码"></a>
    <figcaption>视频号 · 智井AI</figcaption></figure></div>
    <p>© 智井（TOMOAI） · 仅供个人学习与自用，禁止商用</p>`
  for (const [label, href] of links) {
    if (!href) continue
    const a = document.createElement("a")
    a.textContent = label+" ↗"
    a.href = href
    a.target = "_blank"
    a.rel = "noopener noreferrer"
    dialog.querySelector(".official").append(a)
  }
  document.body.append(dialog)
  dialog.querySelector("button").onclick = () => dialog.close()
  button.onclick = () => dialog.showModal()

  const check = dialog.querySelector(".check")
  const output = dialog.querySelector("output")
  if (!repository) {
    check.remove()
    output.remove()
    return
  }
  const key = "tomoai:release:" + repository
  function showVersion(tag) {
    const parts = /^v?(\d+)\.(\d+)\.(\d+)$/.exec(tag)
    if (!parts) throw Error("invalid release")
    const current = version.split(".").map(Number)
    const difference = parts.slice(1).map((n,i)=>Number(n)-current[i]).find(n=>n!==0)
    const newer = difference > 0
    button.classList.toggle("hasUpdate",newer)
    button.title = newer ? "有新版本 "+tag : "关于 TOMOAI"
    if (!newer) {
      output.textContent = "已是最新版本"
      return
    }
    const link = document.createElement("a")
    link.href = github+"/releases/tag/"+encodeURIComponent(tag)
    link.target = "_blank"
    link.rel = "noopener noreferrer"
    link.textContent = "发现新版 "+tag+" · 查看与下载 ↗"
    output.replaceChildren(link)
  }
  async function checkRelease(manual) {
    check.disabled = true
    if (manual) output.textContent = "正在检查…"
    try {
      const res = await fetch("https://api.github.com/repos/"+repository+"/releases/latest",{
        signal:AbortSignal.timeout(8000), credentials:"omit", referrerPolicy:"no-referrer", cache:"no-store"
      })
      if (!res.ok) throw Error(String(res.status))
      const release = await res.json()
      if (release.draft || release.prerelease) throw Error("not stable")
      showVersion(release.tag_name)
      try { localStorage.setItem(key,JSON.stringify({time:Date.now(),tag:release.tag_name})) } catch {}
    } catch (err) {
      if (manual) output.textContent = err.message==="404" ? "未找到公开的正式版本" : "暂时无法检查更新，请稍后重试"
    } finally { check.disabled = false }
  }
  check.onclick = () => checkRelease(true)
  function checkDaily() {
    if (check.disabled) return
    try {
      const cached = JSON.parse(localStorage.getItem(key))
      if (cached && Date.now()-cached.time < 86400000) {
        showVersion(cached.tag)
        return
      }
    } catch {}
    checkRelease(false)
  }
  checkDaily()
  setInterval(checkDaily,86400000)
})()
