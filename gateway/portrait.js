/* EvoSmash simulated athlete profile. Never interpolate model or profile text into markup. */
;(() => {
  'use strict'
  const ui = (tag,cls='',text) => {
    const n=document.createElement(tag)
    if(cls)n.className=cls
    if(text!=null)n.textContent=text
    return n
  }
  const div=(cls,...children)=>{
    const n=ui('div',cls)
    n.append(...children)
    return n
  }
  const svg=(parent,tag,attrs)=>{
    const n=document.createElementNS('http://www.w3.org/2000/svg',tag)
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v)
    parent.append(n)
    return n
  }
  const symbols={
    swap:'M3 8h17l-4-4M21 16H4l4 4',
    close:'M6 6l12 12M6 18 18 6',
    back:'M15 5 8 12l7 7',
    go:'M5 12h14m-6-6 6 6-6 6',
    check:'M4 12l5 5 11-11',
    search:'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0Zm-2 4.5 5 5',
    edit:'M5 15 16 4a2.9 2.9 0 0 1 4 4L9 19l-5 1 1-5Zm9-9 4 4'
  }
  function icon(key){
    const node=document.createElementNS('http://www.w3.org/2000/svg','svg')
    node.setAttribute('aria-hidden','true')
    node.setAttribute('viewBox','0 0 24 24')
    node.classList.add('ep-icon')
    svg(node,'path',{d:symbols[key]})
    return node
  }
  function btn(cls,label,fn,symbol){
    const n=ui('button',cls,label)
    n.type='button'
    if(symbol)n.prepend(icon(symbol))
    n.onclick=fn
    return n
  }
  function avatar(person){
    const letter=Array.from(person.name)[0]
    const seed=Array.from(person.id).reduce((n,c)=>(n*31+c.codePointAt(0))|0,0)
    const a=ui('span','ep-avatar',letter)
    a.style.setProperty('--ep-h',String([225,247,322,209,263,20,342,196][Math.abs(seed)%8]))
    a.setAttribute('aria-hidden','true')
    return a
  }
  function radar(axes,initial,focus){
    const box=div('ep-chart')
    box.setAttribute('role','group')
    box.setAttribute('aria-label','八维能力综合分数，选择维度查看详情')
    const canvas=svg(box,'svg',{viewBox:'0 0 336 308','aria-hidden':'true'})
    const point=(i,r)=>{
      const angle=i*Math.PI/4
      return [168+Math.sin(angle)*r,154-Math.cos(angle)*r]
    }
    const polygon=f=>axes.map((axis,i)=>point(i,f(axis)).join(',')).join(' ')
    const defs=svg(canvas,'defs',{})
    const gradient=svg(defs,'linearGradient',{id:'ep-profile-gradient',x1:'0%',y1:'0%',x2:'100%',y2:'85%'})
    svg(gradient,'stop',{offset:'0%','stop-color':'#8f71f8','stop-opacity':.59})
    svg(gradient,'stop',{offset:'100%','stop-color':'#6697ff','stop-opacity':.22})
    for(let r=110;r>=22;r-=22)svg(canvas,'polygon',{
      points:polygon(()=>r),fill:r===110?'#ffffff69':'none',stroke:'#b4b5de','stroke-opacity':r===110 ? .86 : .62})
    axes.forEach((_,i)=>{
      const [x2,y2]=point(i,110)
      svg(canvas,'line',{x1:168,y1:154,x2,y2,stroke:'#cdd1ec'})
    })
    const shape=svg(canvas,'g',{class:'ep-shape'})
    svg(shape,'polygon',{points:polygon(a=>a.score*1.1),fill:'url(#ep-profile-gradient)',
      stroke:'#6c5cd6','stroke-width':2.2,'stroke-linejoin':'round'})
    const buttons=[],dots=[]
    function select(i){
      buttons.forEach((b,j)=>{
        b.setAttribute('aria-pressed',String(j===i))
        dots[j].setAttribute('class',j===i?'ep-point ep-selected':'ep-point')
      })
      focus(axes[i])
    }
    axes.forEach((axis,i)=>{
      const [cx,cy]=point(i,axis.score*1.1)
      const g=svg(shape,'g',{})
      svg(g,'circle',{cx,cy,r:10,fill:'#6655ed','fill-opacity':.19})
      svg(g,'circle',{cx,cy,r:4.5,fill:'#6a52e5',stroke:'#fff','stroke-width':2})
      dots.push(g)
      const [x,y]=point(i,133)
      const b=btn('ep-axis',axis.name,()=>select(i))
      b.append(ui('b','',axis.score))
      b.style.left=x/336*100+'%'
      b.style.top=y/308*100+'%'
      b.setAttribute('aria-label',axis.name+'，综合 '+axis.score+' 分')
      buttons.push(b)
      box.append(b)
      const [tx,ty]=point(i,117)
      const [ax,ay]=point(i-.5,117),[bx,by]=point(i+.5,117)
      const hit=svg(canvas,'polygon',{points:'168,154 '+ax+','+ay+' '+tx+','+ty+' '+bx+','+by,
        fill:'transparent',cursor:'pointer'})
      hit.onclick=()=>select(i)
    })
    select(initial)
    return box
  }
  window.openPortrait = function({profile:p,people,onSelect,onSave,onGenerate}){
    if(document.querySelector('#evo-portrait'))return
    const modal=ui('dialog')
    modal.id='evo-portrait'
    modal.setAttribute('aria-labelledby','ep-title')
    const title=ui('h2')
    title.id='ep-title'
    const close=btn('ep-round','',()=>modal.close(),'close')
    close.setAttribute('aria-label','关闭能力画像')
    const back=btn('ep-round','',overview,'back')
    back.setAttribute('aria-label','返回能力画像')
    const head=div('ep-head',back,title,close)
    const panel=div('ep-body'),actions=div('ep-actions')
    const alert=ui('p','ep-alert')
    alert.setAttribute('role','alert')
    modal.append(head,panel,alert,actions)
    document.body.append(modal)
    let busy=false
    modal.oncancel=e=>{if(busy)e.preventDefault()}
    modal.onclose=()=>{if(!busy&&!modal.open)modal.remove()}
    modal.onclick=e=>{
      if(e.target!==modal||busy)return
      const r=modal.getBoundingClientRect()
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close()
    }
    function show(name,view){
      title.textContent=name
      modal.dataset.view=view
      back.hidden=view==='overview'
      panel.replaceChildren()
      actions.replaceChildren()
      alert.textContent=''
      panel.scrollTop=0
      if(modal.open)(back.hidden?close:back).focus({preventScroll:true})
    }
    async function submit(callback,leaveFirst=false){
      if(busy)return
      busy=true
      head.inert=panel.inert=actions.inert=true
      alert.textContent='正在更新…'
      modal.setAttribute('aria-busy','true')
      if(leaveFirst)modal.close()
      try{
        await callback()
        if(modal.open)modal.close()
        modal.remove()
      }catch(err){
        alert.textContent=err?.message||'未能完成，请重试。'
        if(!modal.open)modal.showModal()
      }finally{
        modal.removeAttribute('aria-busy')
        head.inert=panel.inert=actions.inert=false
        busy=false
      }
    }
    function overview(){
      show('我的能力画像','overview')
      const identity=div('ep-identity',
        div('ep-line',ui('b','ep-name',p.name),ui('span','ep-rank',p.rank)),
        ui('p','ep-muted',[p.job,p.area].filter(Boolean).join(' · ')))
      const switcher=btn('ep-switch','切换球友',roster,'swap')
      const about=div('ep-who',avatar(p),identity,switcher)
      const report=div('ep-insight')
      report.setAttribute('aria-live','polite')
      const balanced=p.axes.every(a=>a.score===p.axes[0].score)
      const chart=radar(p.axes,Math.max(0,p.axes.findIndex(a=>a.name===p.focus)),a=>{
        const emphasis=balanced?'':a.name===p.focus?' · 优先练习':a.name===p.strength?' · 优势项':''
        report.replaceChildren(
          div('ep-stats',ui('b','',a.name+emphasis),ui('span','', '自评 '+a.self+'　视频 '+a.video)),
          ui('p','',a.observation))
      })
      const summary=balanced ? div('ep-summary',ui('span','','八项分数一致，按目标安排训练')) :
        div('ep-summary',ui('span','','擅长 '+p.strength),ui('span','','优先练 '+p.focus))
      const prefs=p.style+' · 人均预算 '+p.budget+' 元'
      const slots='可开练时间　'+p.free.map(h=>String(h).padStart(2,'0')+':00').join(' / ')
      const pane=div('ep-meta',ui('span','ep-tag','训练目标'),ui('b','ep-goal',p.goal),
        div('ep-bio',ui('p','',prefs),ui('p','',slots)),summary)
      const chartPane=div('ep-viz',chart,ui('p','ep-hint','点击任一维度，查看模拟测评依据'))
      const details=div('ep-detail',pane,report,ui('p','ep-explain','模拟画像 · 综合分由自评 40% 和视频 60% 加权取整，满分 100 分。仅供训练体验。'))
      panel.append(about,div('ep-overview',chartPane,details))
      const plan=btn('ep-main','生成我的训练计划',()=>submit(onGenerate,true))
      plan.append(icon('go'))
      actions.append(btn('ep-alt','编辑画像',edit,'edit'),plan)
    }
    function roster(){
      show('切换模拟球友','roster')
      const search=ui('input')
      search.type='search'
      search.placeholder='搜昵称、职业、区域或训练目标'
      search.setAttribute('aria-label',search.placeholder)
      const filters=div('ep-filters')
      const summary=ui('p','ep-count')
      summary.setAttribute('aria-live','polite')
      const list=div('ep-people')
      const groups=['全部','入门 L0–2','进阶 L3–5','精英 L6–8','专业 P1–4']
      let group=0
      const level=u=>u.rank.startsWith('P')?4:1+Math.floor(Number(u.rank.slice(1))/3)
      function render(){
        const query=search.value.trim().toLowerCase()
        const matches=people.filter(u=>(!group||level(u)===group)&&
          [u.name,u.rank,u.job,u.area,u.style,u.goal,u.focus].join(' ').toLowerCase().includes(query))
        summary.textContent=matches.length+' 位球友 · 选择后将切换当前模拟身份'
        Array.from(filters.children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===group)))
        list.replaceChildren()
        if(!matches.length)list.append(ui('p','ep-empty','没有符合条件的球友，试试其他关键词。'))
        for(const person of matches){
          const selected=person.id===p.id
          const row=btn('ep-person','',selected?overview:()=>submit(()=>onSelect(person.id)))
          if(selected)row.setAttribute('aria-current','true')
          row.append(avatar(person),div('ep-identity',
            div('ep-line',ui('b','',person.name),ui('span','ep-rank',person.rank)),
            ui('p','ep-muted',person.job+' · '+person.area),
            ui('p','ep-pref',person.goal)))
          if(selected)row.append(icon('check'))
          list.append(row)
        }
        list.scrollTop=0
      }
      groups.forEach((name,i)=>filters.append(btn('ep-filter',name,()=>{group=i;render()})))
      search.oninput=render
      panel.append(div('ep-search',icon('search'),search),filters,summary,list)
      render()
    }
    function edit(){
      show('编辑模拟画像','edit')
      const goal=ui('input','ep-goal-field')
      const goalLabel=ui('label','ep-label','训练目标')
      goal.type='text'
      goal.id='ep-target'
      goal.value=p.goal
      goal.maxLength=40
      goal.required=true
      goal.placeholder='说说这次想提升的能力'
      goalLabel.htmlFor=goal.id
      const reset=btn('ep-reset','恢复默认',()=>{
        const base=people.find(u=>u.id===p.id)||p
        goal.value=base.goal
        for(const axis of base.axes){
          const dest=draft.find(a=>a.name===axis.name)
          if(dest){dest.self=axis.self;dest.video=axis.video}
        }
        render()
        alert.textContent='已载入默认值，保存后生效。'
      })
      const draft=p.axes.map(a=>({...a}))
      const tabs=div('ep-tabs')
      const sliders=div('ep-sliders')
      let source='self'
      const titles={self:'个人自评',video:'模拟视频'}
      for(const field of Object.keys(titles)){
        const tab=btn('ep-tab',titles[field],()=>{
          if(check()){source=field;render()}
        })
        tab.dataset.field=field
        tabs.append(tab)
      }
      function check(){
        for(const n of sliders.querySelectorAll('input[type=number]')){
          if(!n.reportValidity())return false
        }
        return true
      }
      function render(){
        for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.dataset.field===source))
        sliders.replaceChildren()
        draft.forEach((a,i)=>{
          const label=ui('label','',a.name)
          const slider=ui('input')
          const field=ui('input')
          slider.type='range'
          slider.id='ep-slider-'+i
          label.htmlFor=slider.id
          field.type='number'
          field.inputMode='numeric'
          field.required=true
          for(const input of [slider,field]){
            input.min='0'
            input.max='100'
            input.step='1'
            input.value=a[source]
            input.setAttribute('aria-label',a.name+titles[source]+(input===field?'分数':'滑块'))
          }
          const result=ui('span','ep-result')
          function compute(){
            result.textContent='综合 '+Math.round(.4*a.self+.6*a.video)
            slider.style.setProperty('--ep-fill',slider.value+'%')
          }
          field.onfocus=()=>field.select()
          field.oninput=()=>{
            if(!field.validity.valid){
              result.textContent='0–100'
              return
            }
            slider.value=field.value
            a[source]=field.valueAsNumber
            compute()
            alert.textContent=''
          }
          slider.oninput=()=>{
            field.value=slider.value
            a[source]=slider.valueAsNumber
            compute()
            alert.textContent=''
          }
          compute()
          sliders.append(div('ep-slider',label,slider,field,result))
        })
      }
      goal.oninput=()=>{goal.setCustomValidity('');alert.textContent=''}
      function save(){
        goal.setCustomValidity(goal.value.trim()?'':'请填写训练目标。')
        if(!goal.reportValidity()||!check())return
        submit(()=>onSave(draft.map(a=>a.self),draft.map(a=>a.video),goal.value.trim()))
      }
      goal.onkeydown=e=>{
        if(e.key==='Enter'&&!e.isComposing&&e.keyCode!==229){e.preventDefault();save()}
      }
      panel.append(div('ep-first',goalLabel,reset),goal,tabs,
        ui('p','ep-instruction','每项填 0–100 的整数。自评占 40%，模拟视频占 60%。'),sliders)
      render()
      actions.append(btn('ep-alt','取消',overview),btn('ep-main','保存画像',save,'check'))
    }
    overview()
    modal.showModal()
  }
})()
