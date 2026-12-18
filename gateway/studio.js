'use strict'
const $ = id => document.getElementById(id)
const el = (tag,cls='',value) => {
  const node = document.createElement(tag)
  if (cls) node.className=cls
  if (value!=null) node.textContent=value
  return node
}
function icon(id) {
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('aria-hidden','true')
  svg.setAttribute('class','icon')
  const use=document.createElementNS(svg.namespaceURI,'use')
  use.setAttribute('href','#'+id)
  svg.append(use)
  return svg
}
function button(label,fn,cls='minor'){
  let b=el('button',cls,label)
  b.type='button'
  b.onclick=fn
  return b
}
const box=$('sentence'),thread=$('thread'),drawer=$('plan'),join=$('join'),loc=$('location')
const day=d=>['周日','周一','周二','周三','周四','周五','周六'][new Date(d+'T12:00:00+08:00').getUTCDay()]
const md=d=>d.slice(5).replace('-','/')
const time=h=>String(h).padStart(2,'0')+':00'
const label=d=>(d===state.today?'今天':day(d))+' '+md(d)
const base=new URL('./api/training/v2/',location.href)
const labels={venue:'球馆',coach:'教练',partner:'搭子',event:'活动'}
const glyph={venue:'court',coach:'coach',partner:'people',event:'calendar'}
const prompts={venue:'我附近有哪些球馆？几点开放，场费是多少？',partner:'帮我找附近水平相近的搭子。',coach:'按我的短板找附近的教练，人均预算 250 元。',event:'附近有哪些活动可以参加？'}
let token='', invite='', company=true, state=null, busy=false, current=null
function controls(){
  const locked=busy||!state
  $('send').disabled=locked||!box.value.trim()
  $('counter').textContent=box.value.length>400?box.value.length+' / 500':''
  box.readOnly=busy
  for (const id of ['generate','new','me','place','openPlan','portrait']) $(id).disabled=locked
  $('joinNow').disabled=busy
  for (const b of document.querySelectorAll('[data-prompt],[data-kind]')) b.disabled=locked
}
async function api(path,data){
  const headers={'X-EvoSmash':'live'}
  if(token)headers.Authorization='Bearer '+token
  if(data)headers['Content-Type']='application/json'
  if(path==='demo/live'&&invite)headers['X-EvoSmash-Invite']=invite
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000)
  try{
    const response=await fetch(new URL(path,base),{headers,method:data?'POST':'GET',cache:'no-store',signal:controller.signal,body:data?JSON.stringify(data):undefined})
    const out=await response.json().catch(()=>({}))
    if(response.status===401){
      token='';state=null
      $('joinWarning').textContent='本次体验已结束，请重新进入。'
      if(drawer.open)drawer.close()
      if(loc.open)loc.close()
      if(!join.open)join.showModal()
    }
    if(!response.ok)throw Error(out.detail||(response.status===429?'请求太快，请稍后再试。':'暂时无法连接，请稍后重试。'))
    return out
  }catch(e){
    if(e.name==='AbortError')throw Error('响应超时，请稍后重试。')
    throw e
  }finally{clearTimeout(timer)}
}
function focus(){if(matchMedia('(pointer:fine)').matches)box.focus({preventScroll:true})}
function resize(){box.style.height='auto';box.style.height=box.scrollHeight+'px';controls()}
function fill(value){box.value=value;resize();box.focus();box.setSelectionRange(value.length,value.length)}
function showSource(reply){
  const model=document.querySelector('.model')
  const trace=reply?.trace
  const name=trace?.status===200?'DeepSeek Flash':reply?
    (reply.origin==='附近知识库'?'附近知识库':'本地推荐'):(company?'DeepSeek Flash':'离线推荐')
  model.replaceChildren(icon('spark'),name)
  model.title=trace?.status===200?
    `本次回复来自 ${trace.model} · ${trace.elapsedMs} ms · 输入 ${trace.inputTokens}，输出 ${trace.outputTokens} tokens`:
    (reply?.origin||name)
  return model.title
}
function home(){
  showSource()
  thread.replaceChildren();thread.hidden=true;current=null
  $('welcome').hidden=$('suggestions').hidden=$('explore').hidden=false
  document.body.classList.remove('chatting')
  box.value='';box.rows=2;box.style.height=''
  $('notice').textContent=''
}
function refresh(){
  const p=state.profile, x=state.plan[0], done=state.history.length
  $('area').textContent=state.location.name
  $('place').title='更换附近位置 · '+state.location.name
  $('me').textContent=p.name.slice(-1)
  $('greeting').textContent=p.name+'，今天'
  $('profileLabel').textContent=p.rank+' · '+p.style+'   '+p.focus+' '+p.axes.find(a=>a.name===p.focus).score+' 分  ·  八维画像'
  $('mini').textContent=x?md(x.day)+' · '+x.focus:'还没有安排'
  $('progress').style.strokeDasharray=(done?100*done/(done+state.plan.length):0)+' 100'
  $('date').textContent=p.name+' · '+p.rank+' · '+p.style
  $('duration').textContent=x?x.focus+'专项 · '+x.minutes+' 分钟':'准备下一次训练'
  $('summary').textContent='待练 '+state.plan.length+' 次  ·  已练 '+done+' 次'
  controls()
}
async function start(){
  if(busy)return
  busy=true;controls();$('joinWarning').textContent=''
  try{
    token=(await api('demo/live',{})).token
    state=await api('companion')
    if(join.open)join.close()
    $('invite').value=''
    home();refresh();focus()
  }catch(e){
    $('joinWarning').textContent=e.message
    if(company&&!join.open)join.showModal()
    else $('notice').textContent=e.message
  }finally{busy=false;controls()}
}
async function update(data,reset=false){
  if(busy)throw Error('请稍等，正在处理上一次请求。')
  busy=true;controls()
  try{
    const changed=await api('companion',data)
    state={...state,...changed}
    if(reset)home()
    else retire()
    refresh()
  }finally{busy=false;controls()}
}
function generate(){
  if(busy)return
  const q=box.value.trim()
  send(q?'按我的画像定制一周计划，'+q:'结合我的八维画像、目标和上次反馈，定制一周三次的训练计划，告诉我先练什么和怎么复测。')
}
function profile(){
  if(!state||busy)return
  window.openPortrait({people:state.people,profile:state.profile,
    onSelect:async id=>{await update({action:'select',id},true)},
    onSave:async (selfScores,videoScores,goal)=>{
      await update({action:'edit',selfScores,videoScores,goal},true)
      $('notice').textContent=state.saved?'画像已更新。可重新定制，已选的计划会保留到确认新方案。':'画像和建议计划已更新。'
    },onGenerate:generate})
}
function areas(){
  $('locStatus').textContent=''
  const list=$('areas');list.replaceChildren()
  const change=async site=>{
    if(busy)return
    try{
      await update({action:'place',...site})
      loc.close()
      $('notice').textContent='已切换至'+state.location.name+'，新查询按这里计算。'
    }catch(e){$('locStatus').textContent=e.message}
  }
  const device=button('使用当前位置',()=>{
    if(!navigator.geolocation){$('locStatus').textContent='当前浏览器不支持定位，请选择片区。';return}
    device.disabled=true
    $('locStatus').textContent='请在浏览器中确认定位权限…'
    navigator.geolocation.getCurrentPosition(pos=>{
      device.disabled=false
      if(loc.open&&device.isConnected)change({id:'device',lat:+pos.coords.latitude.toFixed(2),lon:+pos.coords.longitude.toFixed(2)})
    },()=>{device.disabled=false;$('locStatus').textContent='未获得定位，可以改选下方模拟片区。'},{enableHighAccuracy:false,timeout:8500})
  },'site device')
  device.prepend(icon('pin'));list.append(device)
  for(const p of state.places){
    const b=button(p.name,()=>change({id:p.id}),'site')
    if(p.id===state.location.id)b.append(icon('check'))
    list.append(b)
  }
  loc.showModal()
}
function disclosure(title,body,open=false){
  const d=el('details','fold')
  d.append(el('summary','',title),body);d.open=open
  return d
}
function schedule(s,expanded=false){
  const card=el('section','schedule')
  const head=el('div','slot')
  head.append(el('b','',label(s.day)+'  '+time(s.hour)),el('small','',s.focus+' · '+s.minutes+' 分钟'))
  card.append(head)
  if(s.choice){
    const c=s.choice
    card.append(el('p','selected',labels[c.kind]+' · '+c.title+'  ¥'+c.price+' / 人'),el('p','note',c.subtitle))
    if(c.kind==='partner'){
      const copy=button('复制约练邀请',async()=>{
        const invite='嗨，'+c.title+'！'+label(c.day)+' '+time(c.hour)+'，一起去'+c.venue+'练'+s.focus+'吗？预计 '+s.minutes+' 分钟，人均约 '+c.price+' 元。\n（羽球宝模拟邀约，不代表实际预约。）'
        try{await navigator.clipboard.writeText(invite);copy.textContent='邀请已复制，未发送'}
        catch{copy.replaceWith(el('p','note',invite))}
      })
      card.append(copy)
    }
  }
  const list=el('div','sequence')
  for(const step of s.steps){
    const row=el('div','exercise')
    row.append(el('b','',step.title),el('small','',step.minutes+' 分钟'),el('p','',step.detail))
    list.append(row)
  }
  list.append(el('p','tip',s.tip))
  card.append(disclosure(s.steps.slice(1,-1).map(x=>x.title).join(' · '),list,expanded))
  return card
}
function showPlan(){
  if(!state||busy)return
  $('openPlan').setAttribute('aria-expanded','true')
  const list=$('days');list.replaceChildren()
  const fee=state.plan.reduce((sum,s)=>sum+(s.choice?.price||0),0)
  list.append(el('p','planIntro',state.saved?'已确认的模拟安排':'按画像自动生成 · 可调整'))
  if(state.plan.length){
    const x=state.plan[0]
    list.append(el('p','note',x.why))
    for(const s of state.plan)list.append(schedule(s))
    const budget=el('section','money')
    budget.append(el('b','','已选服务合计  ¥'+fee),el('span','','仅统计已选服务，未选场地不计价。'))
    list.append(budget)
    const feel=el('div','feel')
    const msg=el('p','note','模拟打卡 · 这次练下来感觉如何？')
    list.append(msg,feel)
    for(const id of ['轻松','合适','吃力']){
      feel.append(button(id,async()=>{
        if(busy)return
        try{await update({action:'finish',id,ticket:x.key});showPlan()}
        catch(e){msg.textContent=e.message}
      }))
    }
    list.append(button('移除下次安排',async()=>{
      if(!confirm('从这份模拟计划中移除下一次训练？'))return
      try{await update({action:'unplan',ticket:x.key});showPlan()}catch(e){msg.textContent=e.message}
    },'plain'))
  }
  if(state.history.length){
    list.append(el('p','planIntro','训练记录  ·  最近 '+state.history.length+' 次'))
    for(const a of state.history)list.append(el('p','note',md(a.day)+'   '+a.focus+' '+a.minutes+' 分钟   ·   '+a.feedback+'   ·   ¥'+a.cost))
    list.append(el('p','tip','下次推荐会参考“'+state.feedback+'”的感受。重新测评后再更新能力分。'))
  }
  list.append(button('重新定制一周计划',()=>{drawer.close();generate()},'primary'))
  if(!drawer.open)drawer.showModal()
  drawer.querySelector('.sheet').scrollTop=0
}
function retire(){
  if(!current)return
  for(const node of current.querySelectorAll('[data-save]'))node.remove()
  current=null
}
function options(panel,d){
  const result=el('div','replyBody')
  current=result
  const note=el('div','note')
  const actions=el('div','responseActions')
  const saveBtn=(text,c,cls)=>{
    const b=button(text,async()=>{
      if(busy||current!==result)return
      if(b.dataset.ready!=='yes'){
        for(const other of result.querySelectorAll('[data-save]')){
          other.dataset.ready='no';other.textContent=other.dataset.save
        }
        b.dataset.ready='yes';b.textContent='确认替换下次安排'
        if(d.sessions.length>1)b.textContent='确认替换本周安排'
        return
      }
      try{
        await update({action:'choose',id:c?.id||'',ticket:d.ticket})
        note.textContent='已更新模拟计划。没有对外预约或支付。'
        actions.prepend(button('查看计划',showPlan,'primary'))
        showPlan()
      }catch(e){$('notice').textContent=e.message}
    },cls)
    b.dataset.save=text
    return b
  }
  result.append(el('p','lead',d.message))
  if(d.training){
    result.append(el('p','tagline',d.sessions.length>1?'接下来一周  ·  '+d.sessions.length+' 次训练':'建议安排  ·  '+(d.sessions[0].solo?'单练':'配合练习')))
    for(const [i,s] of d.sessions.entries())result.append(schedule(s,i===0&&d.sessions.length===1))
    const more=el('div','sources')
    more.append(el('p','',d.sessions[0].why))
    const seen=new Set()
    for(const s of d.sessions)for(const x of s.sources){
      if(seen.has(x.id))continue
      seen.add(x.id)
      more.append(el('b','',x.id+'  '+x.title),el('p','',x.text))
    }
    result.append(disclosure('看推荐依据和训练方法',more))
    result.append(saveBtn(d.sessions.length>1?'使用这周计划':'采用训练方案',null,'primary'))
  }
  if(d.items){
    const resources=el('section','resources')
    resources.append(el('p','tagline',d.area+' · '+label(d.day)+' · '+(d.budget==null?'预算不限':'人均 ≤ ¥'+d.budget)))
    if(d.note)resources.append(el('p','note',d.note))
    const cards=el('div','choices')
    for(const c of d.items){
      const card=el('section','option')
      const top=el('div','slot')
      const name=el('b','',c.title)
      name.prepend(icon(glyph[c.kind]))
      top.append(name,el('strong','','¥'+c.price+' / 人'))
      const descr=el('div','subline',labels[c.kind]+' · '+c.direction+'侧 '+c.distance+' km  ·  '+c.subtitle)
      card.append(top,descr,el('p','',c.why),el('p','note',c.detail))
      const foot=el('div','slot')
      foot.append(el('small','',c.source),saveBtn('选入计划',c,'miniAction'))
      card.append(foot)
      cards.append(card)
    }
    resources.append(cards)
    if(d.training&&d.items.length)result.append(disclosure('查看附近'+(labels[d.kind]||'服务')+'  ·  '+d.items.length,resources,d.kind!=='all'))
    else result.append(resources)
  }
  result.append(note)
  if(!d.paused&&d.items){
    if(d.kind!=='partner'&&!d.sessions[0].solo)actions.append(button('找搭子',()=>send('那天找个同水平的搭子呢？')))
    if(d.kind!=='venue')actions.append(button('看球馆',()=>send('那天附近哪些球馆有空场？')))
    if(d.kind!=='coach'&&!d.sessions[0].solo)actions.append(button('找教练',()=>fill('那天想找擅长'+d.sessions[0].focus+'的教练，预算 200 元。')))
  }
  const copy=button('',async()=>{
    try{await navigator.clipboard.writeText(result.innerText);copy.replaceChildren(icon('check'));setTimeout(()=>copy.replaceChildren(icon('copy')),1600)}
    catch{$('notice').textContent='无法直接复制，请长按文字选择。'}
  },'round')
  copy.setAttribute('aria-label','复制建议');copy.title='复制建议';copy.append(icon('copy'))
  actions.append(copy)
  panel.replaceChildren(result,actions)
}
async function send(text,kind){
  const value=text.trim()
  if(!value||busy||!state)return
  retire();busy=true;controls()
  $('notice').textContent=''
  $('welcome').hidden=$('suggestions').hidden=$('explore').hidden=true
  thread.hidden=false;document.body.classList.add('chatting')
  const reply=el('article','reply'),heading=el('div','replyHeading'),panel=el('div','answer')
  const user=el('div','user',value)
  heading.append(icon('brand'),'羽球宝')
  const wait=el('div','wait',kind?'正在查找附近的'+labels[kind]:'正在核对画像、训练方法和可用时段')
  wait.append(el('i'),el('i'),el('i'))
  panel.append(wait);reply.append(heading,panel)
  thread.append(user,reply)
  box.value='';box.rows=1;box.style.height='';controls()
  thread.scrollTop=thread.scrollHeight
  try{
    const data=await api('companion',{action:kind?'browse':'ask',text:value,kind:kind||'all'})
    heading.title=showSource(data)
    options(panel,data)
    requestAnimationFrame(()=>{thread.scrollTop+=user.getBoundingClientRect().top-thread.getBoundingClientRect().top-15})
  }catch(e){
    panel.replaceChildren(el('p','',e.message),button('重新编辑',()=>fill(value)))
  }finally{busy=false;controls()}
}
$('compose').onsubmit=e=>{e.preventDefault();send(box.value)}
box.oninput=resize
box.onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229&&!busy){
    e.preventDefault();send(box.value)
  }
}
$('openPlan').onclick=showPlan
$('closePlan').onclick=()=>drawer.close()
drawer.onclose=()=>$('openPlan').setAttribute('aria-expanded','false')
$('closePlace').onclick=()=>loc.close()
for(const d of [drawer,loc])d.onclick=e=>{if(e.target===d)d.close()}
$('place').onclick=areas
$('portrait').onclick=$('me').onclick=profile
$('generate').onclick=generate
$('new').onclick=async()=>{
  if(box.value.trim()&&!confirm('清空输入并开始新对话？'))return
  try{await update({action:'reset'},true);focus()}catch(e){$('notice').textContent=e.message}
}
for(const b of document.querySelectorAll('[data-prompt]'))b.onclick=()=>fill(b.dataset.prompt)
for(const b of document.querySelectorAll('[data-kind]'))b.onclick=()=>send(prompts[b.dataset.kind],b.dataset.kind)
join.oncancel=e=>e.preventDefault()
$('login').onsubmit=e=>{
  e.preventDefault()
  invite=$('invite').value.trim().toUpperCase().replace(/[\s-]/g,'')
  if(!/^[A-Z0-9]{8,32}$/.test(invite)){$('joinWarning').textContent='请向分享人索取团队体验码。';return}
  start()
}
async function boot(){
  controls()
  const hash=location.hash.slice(1)
  if(hash)history.replaceState(null,'',location.pathname)
  try{
    company=(await (await fetch('./mode',{cache:'no-store'})).json()).company
    if(company){
      if(/^[a-zA-Z0-9-]{8,32}$/.test(hash))invite=hash.toUpperCase().replace(/-/g,'')
      if(!invite){join.showModal();return}
    }
    await start()
  }catch{$('notice').textContent='服务暂时无法连接，请刷新页面。'}
}
boot()
