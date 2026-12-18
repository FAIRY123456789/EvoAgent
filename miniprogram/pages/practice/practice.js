const api = require('../../utils/api')
Page({
  data:{loading:true,error:'',pending:false,saved:false,amount:'',task:null},
  onLoad({planId,blockId}) {
    this.who=api.identity()
    if (!planId || !blockId) return this.setData({error:'未指定计划练习，请返回训练页。',loading:false})
    this.path='/plans/'+encodeURIComponent(planId)+'/blocks/'+encodeURIComponent(blockId)
  },
  onHide() { this.active=false; this.tick=(this.tick||0)+1 },
  onUnload() { this.onHide() },
  valid(tick) { return this.active && tick===this.tick && this.who===api.identity() },
  async onShow() {
    if (!this.path) return
    if (this.who!==api.identity()) return this.setData({loading:false,task:null,error:'账号已切换，请返回训练页。'})
    this.active=true
    const tick=this.tick=(this.tick||0)+1
    this.setData({loading:true,pending:false,error:''})
    try {
      const r=await api.request(this.path)
      if (!this.valid(tick)) return
      const retry=api.read('practice')
      this.retry=retry && retry.path===this.path && retry.version===r.version?retry:null
      if (r.record && this.retry) { api.save('practice',null); this.retry=null }
      this.setData({task:r.task, name:r.name, version:r.version, loading:false,
        saved:!!r.record, amount:String(r.record?r.record.actualCount:this.retry?this.retry.count:r.task.count),
        retry:!!this.retry, whole:r.record && r.record.actualCount===r.task.count})
    } catch(e) { if (this.valid(tick)) this.setData({loading:false,error:e.message,task:null}) }
  },
  amount(e) { if (!this.retry) this.setData({amount:e.detail.value}) },
  async record() {
    if (!this.active || this.data.loading || this.data.saved || this.data.pending || !this.data.task) return
    const tick=this.tick
    const count=Number(this.data.amount)
    if (!Number.isInteger(count) || count<1 || count>this.data.task.count)
      return this.setData({error:'请按实际完成量填写，不能超过一组。'})
    if (!this.retry) this.retry={id:api.key(),count,path:this.path,version:this.data.version}
    api.save('practice',this.retry)
    this.setData({pending:true,error:''})
    try {
      const r=await api.request(this.path+'/complete','POST',{baseVersion:this.retry.version,actualCount:this.retry.count,unit:this.data.task.unit},this.retry.id)
      if (!this.valid(tick)) return
      api.save('practice',null)
      this.setData({saved:true,pending:false,retry:false,whole:r.whole})
    } catch(e) {
      if (this.valid(tick)) this.setData({pending:false,error:e.message,retry:true})
    }
  },
  back() { wx.navigateBack() }
})
