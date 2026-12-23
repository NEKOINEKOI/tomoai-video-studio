(()=>{
 const tasks={chapters:'内容分段',shots:'画面提示',titles:'整套标题',screen:'画面两行标题',short:'短标题',long:'长标题',topics:'话题',rewrite:'知识库改稿',proof:'配音稿校对',subtitles:'字幕断行',storyboard:'MG 分镜'}
 const dialog=document.createElement('dialog')
 dialog.id='modelDialog';dialog.setAttribute('aria-label','API 设置')
 document.body.append(dialog)
 const style=document.createElement('style')
 style.textContent=`
 #modelDialog{width:min(580px,92vw);max-height:86vh;overflow:auto;background:#1b1924;color:#eeeaf7;border:1px solid #423b51;border-radius:18px;padding:24px;box-sizing:border-box;color-scheme:dark}
 #modelDialog::backdrop{background:#090712a8}
 #modelDialog h2{font-size:18px;margin:0}
 #modelDialog .md-row{display:flex;align-items:center;gap:12px;justify-content:space-between}
 #modelDialog .md-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0}
 #modelDialog label{display:grid;gap:5px;font-size:12px;color:#c1bbcf}
 #modelDialog input,#modelDialog select{width:100%;box-sizing:border-box;background:#13121a;color:#f0edfc;border:1px solid #403c4c;border-radius:8px;padding:9px;font-size:13px}
 #modelDialog article{border-top:1px solid #363343;padding:8px 0}
 #modelDialog small{display:block;color:#b7afc7;font-size:12px;margin:12px 0}
 #modelDialog button{font-size:13px;padding:7px 12px}
 #modelDialog output{color:#ffbcab;font-size:12px;flex:1}
 #modelDialog .md-end{position:sticky;bottom:-24px;background:#1b1924;padding:14px 0}
 `
 document.head.append(style)
 async function request(data){
   const res=await fetch('/api/model-settings',data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{cache:'no-store'})
   if(res.status===404)throw Error('请通过桌面启动器打开新版工作台')
   const result=await res.json()
   if(!res.ok)throw Error(result.error||'保存失败')
   return result
 }
 function render(data){
   dialog.innerHTML=`<div class="md-row"><h2>API 设置</h2><button data-close aria-label="关闭">×</button></div>
   <small>使用在线服务时，对应文稿或字幕会发送给该服务，可能产生费用。密钥仅保存在本机。</small>
   <div class="md-grid" data-routes></div>
   <div class="md-row"><strong>OpenAI 兼容服务</strong><button data-add>＋ 添加服务</button></div>
   <div data-list></div>
   <div class="md-row md-end"><output></output><button data-save class="primary">保存 API 设置</button></div>`
   const q=s=>dialog.querySelector(s)
   q('[data-close]').onclick=()=>dialog.close()
   const selects={}
   for(const [key,label] of Object.entries(tasks)){
     const row=document.createElement('label')
     row.textContent=label
     const sel=selects[key]=document.createElement('select')
     sel.dataset.task=key
     row.append(sel);q('[data-routes]').append(row)
   }
   function refresh(){
     for(const [key,sel] of Object.entries(selects)){
       const local=['chapters','shots'].includes(key)
       const current=sel.value
       sel.replaceChildren(new Option(local?'本地 Bonsai':['screen','short','long','topics'].includes(key)?'跟随整套标题':'工作台默认',''))
       if(local)sel.add(new Option('工作台默认 API','default'))
       for(const item of data.profiles)sel.add(new Option(item.name||'新服务',item.id))
       sel.value=current
       if(sel.selectedIndex<0)sel.selectedIndex=0
     }
   }
   function add(item){
     const section=document.createElement('article')
     section.innerHTML=`<div class="md-grid">
     <label>服务名称<input data-prop="name" placeholder="例如：写作助手"></label>
     <label>模型名<input data-prop="model" placeholder="模型 ID"></label>
     <label>Base URL<input data-prop="base_url" placeholder="https://…/v1"></label>
     <label>API Key<input type="password" autocomplete="off" data-prop="api_key"></label>
     </div><button>移除服务</button>`
     for(const el of section.querySelectorAll('input')){
       const k=el.dataset.prop
       el.value=item[k]||''
       if(k==='api_key')el.placeholder=item.has_key?'留空保留，换地址需重填':'本机服务可留空'
       el.oninput=()=>{item[k]=el.value.trim();if(k==='name')refresh()}
     }
     section.querySelector('button').onclick=()=>{
       if(Object.values(selects).some(sel=>sel.value===item.id)){
         q('output').textContent='请先切换使用该服务的功能';return
       }
       data.profiles=data.profiles.filter(p=>p!==item);section.remove();refresh()
       q('output').textContent='保存后生效'
     }
     q('[data-list]').append(section)
   }
   data.profiles.forEach(add);refresh()
   for(const [k,v] of Object.entries(data.routes))if(selects[k])selects[k].value=v
   q('[data-add]').onclick=()=>{
     const item={id:crypto.randomUUID()}
     data.profiles.push(item);add(item);refresh()
     q('[data-list]').lastElementChild.querySelector('input').focus()
   }
   q('[data-save]').onclick=async e=>{
     const btn=e.currentTarget;btn.disabled=true
     for(const [k,sel] of Object.entries(selects))data.routes[k]=sel.value
     try{await request(data);dialog.close()}
     catch(err){q('output').textContent=err.message}
     finally{btn.disabled=false}
   }
 }
 dialog.onclose=()=>dialog.replaceChildren()
 document.addEventListener('click',async e=>{
   if(!e.target.closest('[data-model-settings]'))return
   dialog.textContent='读取设置…';dialog.showModal()
   try{render(await request())}catch(err){dialog.textContent=err.message}
 })
})()
