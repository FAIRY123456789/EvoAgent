const api = require('../../utils/api')
const config = require('../../utils/config')
const options = [
  { id:'clear_fh', name:'正手高远球', desc:'周四 · 每组 4 分钟 · 需搭档' },
  { id:'fw_fh_back', name:'正手后退步法', desc:'周五 · 每组 3 分钟 · 单人' },
  { id:'fw_fh_net', name:'正手上网步法', desc:'周六 · 共 10 分钟 · 锁定' }
]
const initial = [17,18,19,21].map((day,i) => ({
  day:'2026-12-'+day, seconds:[720,720,1080,600][i], court:true, partner:i!==1
}))
const fmt = s => (Math.floor(s/60) ? Math.floor(s/60)+'分' : '') + (s%60 ? s%60+'秒' : '') || '0分'
const reasons = {
  LOCKED:'锁定练习不能删除或挪动，请换个时段。',
  SHORT_TIME:'可用时间不足，可延长时段或手动选择其他日期。',
  MISSING_PARTNER:'没有搭档，请改选有搭档的时段。',
  MISSING_COURT:'需要场地，请改选有场地的时段。',
  OUTSIDE_WINDOW:'目标日期没有可用时段，请选择已有日期。',
  PAIN:'请暂停训练。待你或专业人员判断后再决定是否继续。',
  UNAUTHORIZED:'不能自行删减或增加练习，请核对计划。',
  NOTHING_LEFT:'指定练习已经全部完成。', CANCEL:'保留原计划。', SAME_DAY:'日期未变，保留原计划。'
}
function model(plan, names) {
  const done = new Map(plan.completed.filter(e => e.verified && e.taskId).map(e => [e.blockId, e]))
  return plan.tasks.map(t => {
    let whole = 0
    const pending = []
    t.blocks.forEach(id => {
      const record = done.get(id)
      if (record && record.taskId === t.id && record.actualCount === t.count && record.unit === t.unit) whole++
      else pending.push({ id, day: (t.dates||{})[id] || t.day, partial:!!record })
    })
    const next = pending.find(b => b.day === plan.clock.slice(0,10))
    return {id:t.id, name:names[t.skillId], locked:t.locked, whole, pending:pending.length,
      total:t.blocks.length, volume:t.count+t.unit+'/组', block:next ? next.id : '',
      dates: pending.map(b=>b.day.slice(5)).filter((d,i,list)=>list.indexOf(d)===i).join(' / '),
      partial:pending.some(b=>b.partial)}
  })
}
function base() {
  return {enabled:config.enabled, profile:api.account(), plan:null, cards:[], loading:false, busy:false, error:'',
    draft:null, manual:false, creating:false, text:'', example:'', reason:'', note:'', deadline:false,
    agentTasks:[], agentLabel:'', liveMode:false,
    options, goals:['综合','步法','高远球'], goalIndex:0, chosen:options.map(o=>o.id),
    windows:initial, edits:[], labels:[], splits:['全部余量','前 1 组','前 2 组'], preview:false}
}
Page({
  data:base(),
  stop() { clearTimeout(this.timer); this.generation=(this.generation || 0)+1 },
  live(g) { return this.visible && this.generation===g && this.who===api.identity() },
  onHide() { this.visible=false; this.stop() },
  onUnload() { this.onHide() },
  async onShow() {
    this.stop()
    this.visible=true
    if (this.who!==api.identity()) { this.pending=null; this.setData(base()) }
    this.who=api.identity()
    if (!config.enabled) return
    const g=this.generation
    this.setData({loading:true, error:'', busy:false, deadline:false, draft:null})
    const ref=api.read('reference')
    api.save('reference', null)
    try {
      const r=await api.request('/plans/current'+(ref?'?reference='+encodeURIComponent(ref):''))
      if (!this.live(g)) return
      this.setData({plan:r.plan, cards:r.plan?model(r.plan,r.names):[], example:r.example, loading:false,
        agentTasks:r.agentTasks||[],agentLabel:'',liveMode:!!r.live,
        note:r.reference?'未找到可核验的测评，本次仅按计划和打卡调整。':''})
      const pending=api.read('draft')
      if (pending) return this.watch(pending, g, 0)
    } catch(e) { this.fail(g,e) }
  },
  fail(g,e) {
    if (!this.live(g)) return
    const stale=[404,409,410].includes(e.status)
    if (stale) {
      for (const k of ['draft','submit','confirm']) api.save(k,null)
    }
    this.setData({loading:false,busy:false,error:e.message || '请刷新后重试。',draft:stale?null:this.data.draft})
  },
  switchAccount() {
    this.stop()
    api.changeAccount(api.account()==='first'?'sample':'first')
    return this.onShow()
  },
  type(e) { this.setData({text:e.detail.value}); this.pending=null },
  chooseTask(e) {
    if (this.data.busy) return
    const task=this.data.agentTasks[Number(e.currentTarget.dataset.index)]
    if (task) this.setData({text:task.text, error:''})
    this.pending=null
  },
  quick(e) {
    const text=e.currentTarget.dataset.text
    this.setData({text:text==='example'?this.data.example:this.data.text+text})
    this.pending=null
  },
  send() {
    const text=this.data.text.trim()
    if (!text) return this.setData({error:'请先说说哪里变了，或点手动改。'})
    return this.submit({text})
  },
  answer(e) {
    return this.submit({text:e.currentTarget.dataset.value, parentDraftId:this.data.draft.draftId})
  },
  async submit(extra) {
    if (this.data.busy) return
    this.stop()
    const plan=this.data.plan
    const body=Object.assign({planId:plan?plan.planId:null,baseVersion:plan?plan.version:0},extra)
    const serial=JSON.stringify(body)
    if (!this.pending || this.pending.serial!==serial || this.pending.who!==this.who)
      this.pending={serial, id:api.key(), who:this.who}
    const g=this.generation, request=this.pending
    this.setData({busy:true,error:'',deadline:false})
    try {
      const r=await api.request('/adjustments','POST',body,request.id)
      if (request.who!==api.identity() || this.pending!==request) return
      api.save('draft', r.draftId)
      this.pending=null
      if (!this.live(g)) { if (this.visible) this.onShow(); return }
      this.setData({draft:null,manual:false,creating:false})
      this.watch(r.draftId,g,1)
    } catch(e) { this.fail(g,e) }
  },
  watch(id,g,delay) {
    const until=Date.now()+20000
    this.setData({busy:true})
    const poll=async wait => {
      if (!this.live(g) || id!==api.read('draft')) return
      const left=until-Date.now()
      if (left<=0) return this.setData({busy:false,deadline:true,error:'等待已满 20 秒，原计划未变。请刷新查看。'})
      try {
        const d=await api.request('/adjustments/'+id,'GET',undefined,undefined,Math.min(left,8000))
        if (!this.live(g) || api.read('draft')!==id) return
        if (d.status==='PENDING') {
          const next=Math.min(wait+1,3)
          this.timer=setTimeout(()=>poll(next),Math.max(0,Math.min(next*1000,until-Date.now())))
          return
        }
        if (d.status!=='DONE') {
          api.save('draft',null)
          return this.setData({busy:false,error:'未能完成试算，原计划未变。可手动改或重试。'})
        }
        const p=d.proposal
        const reason=(p.shortage?'还差 '+fmt(p.shortage)+'。':'')+(reasons[p.reasonCodes[0]]||'')
        const daily=p.daily.map(row=>({day:row.day.slice(5),use:fmt(row.used),max:fmt(row.limit),over:row.used>row.limit}))
        let agentLabel=''
        const tr=d.trace
        if (tr && tr.strategy==='A') {
          if (tr.fallbackReason) agentLabel='已回到本地规则，请核对建议。'
          else if (tr.modelCalls) agentLabel='DeepSeek · '+tr.modelCalls+' 次请求 · '+tr.previews+' 次工具试算'
        }
        this.setData({draft:d, daily, reason, agentLabel, busy:false,manual:false,creating:false})
      } catch(e) { this.fail(g,e) }
    }
    this.timer=setTimeout(()=>poll(delay),delay*1000)
  },
  async confirm() {
    if (this.data.busy || !this.data.draft || !this.data.draft.proposal.confirmable) return
    const g=this.generation
    const {draftId,proposal}=this.data.draft
    const last=api.read('confirm')
    const id=last && last.draftId===draftId?last.id:api.key()
    api.save('confirm',{draftId,id})
    this.setData({busy:true,error:''})
    try {
      await api.request('/adjustments/'+draftId+'/confirm','POST',{baseVersion:proposal.baseVersion},id)
      if (!this.live(g)) return
      api.save('confirm',null); api.save('draft',null)
      this.setData({text:'',draft:null})
      wx.showToast({title:'计划已生效',icon:'success'})
      return this.onShow()
    } catch(e) { this.fail(g,e) }
  },
  async cancel() {
    const id=api.read('draft')
    this.stop()
    const g=this.generation
    api.save('draft',null); api.save('confirm',null)
    this.pending=null
    this.setData({draft:null,manual:false,creating:false,busy:false,error:''})
    if (id) {
      try { await api.request('/adjustments/'+id,'DELETE') }
      catch(e) { if (this.live(g) && ![404,410].includes(e.status)) this.setData({error:'已退出预览，取消未同步。请刷新核实。'}) }
    }
  },
  edit() {
    const {plan,cards}=this.data
    const windows=(plan?plan.windows:initial).map(w=>Object.assign({},w,{minutes:w.seconds/60}))
    const edits=cards.filter(c=>!c.locked && c.pending).map(c=>({id:c.id,name:c.name,pending:c.pending,target:0,firstGroups:0}))
    this.setData({manual:!!plan,creating:!plan,windows,edits,error:'',preview:false,
      labels:['保持原位'].concat(windows.map(w=>w.day.slice(5)))})
  },
  pickGoal(e) {
    const goalIndex=Number(e.detail.value)
    this.setData({goalIndex,chosen:options.filter(o=>!goalIndex || (goalIndex===1?o.id!=='clear_fh':o.id==='clear_fh')).map(o=>o.id)})
  },
  pickSkills(e) { this.setData({chosen:e.detail.value}) },
  change(e) {
    const {group,index,field}=e.currentTarget.dataset
    const rows=this.data[group].map(row=>Object.assign({},row))
    rows[index][field]=['firstGroups','target'].includes(field)?Number(e.detail.value):e.detail.value
    this.setData({[group]:rows})
  },
  preview(e) { this.setData({preview:e.detail.value}) },
  saveForm() {
    const {creating,goals,goalIndex,chosen,edits,windows,preview}=this.data
    if (windows.some(w=>!String(w.minutes).match(/^\d{1,3}$/))) return this.setData({error:'请填写每个时段的可用分钟数。'})
    const fields={windows:windows.map(w=>({day:w.day,seconds:Number(w.minutes)*60,court:w.court,partner:w.partner,equipment:w.equipment||null})),
      intent:preview?'PREVIEW':'ADJUST'}
    if (creating) {
      if (!chosen.length) return this.setData({error:'至少选择一个练习。'})
      fields.goal=goals[goalIndex]
      fields.skillIds=chosen
    } else {
      fields.moves=edits.filter(e=>e.target).map(e=>({taskId:e.id,days:[windows[e.target-1].day],firstGroups:e.firstGroups}))
      fields.keep=edits.filter(e=>!e.target).map(e=>e.id)
      if (!fields.moves.length) return this.setData({error:'请选择至少一个目标日期。'})
    }
    return this.submit({fields})
  },
  practice(e) {
    const block=e.currentTarget.dataset.block
    if (!block || !this.data.plan) return
    wx.navigateTo({url:'/pages/practice/practice?planId='+encodeURIComponent(this.data.plan.planId)+'&blockId='+encodeURIComponent(block)})
  }
})
