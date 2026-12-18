const assert = require('node:assert/strict')
const test = require('node:test')
const fs = require('node:fs')
const path = require('node:path')
const config = require('../miniprogram/utils/config')
const api = require('../miniprogram/utils/api')
const storage = new Map(), requests = []
const port = process.env.LAB_WX_PORT
if (port) config.baseURL = 'http://127.0.0.1:'+port+'/api/training/v2'
let lastPage, target, offline=false, hold, failRecord=false
global.wx = {
  getStorageSync(k){ return storage.get(k) },
  setStorageSync(k,v){ storage.set(k,v) },
  removeStorageSync(k){ storage.delete(k) },
  showToast(){},
  navigateBack(){},
  navigateTo({url}){ target=url },
  switchTab({url}){ target=url },
  async request(r){
    requests.push(r)
    if (offline || (failRecord && r.url.endsWith('/complete'))) return r.fail({})
    if (hold) return hold(r)
    assert.ok(port,'Use python lab.py verify for loopback integration')
    const res=await fetch(r.url,{method:r.method,headers:r.header,body:r.data?JSON.stringify(r.data):undefined})
    r.success({statusCode:res.status,data:await res.json()})
  }
}
global.Page = page => { lastPage=page }
function load(name) {
  const file=require.resolve('../miniprogram/pages/'+name+'/'+name+'.js')
  delete require.cache[file]
  require(file)
  return Object.assign({},lastPage,{data:structuredClone(lastPage.data),setData(v){Object.assign(this.data,v)}})
}
const event = data => ({currentTarget:{dataset:data}})
const sleep = ms=>new Promise(ok=>setTimeout(ok,ms))
async function shown(page) {
  for(let i=0;i<200 && page.data.busy;i++) await sleep(35)
  assert.equal(page.data.error,'')
  assert.ok(page.data.draft)
  return page.data.draft.proposal
}
test('tabBar + handlers + flat reference + lifecycle guard', async()=>{
  const app=require('../miniprogram/app.json')
  assert.ok(app.tabBar.list.find(t=>t.pagePath==='pages/training/training'))
  for (const n of ['training','practice','result']) {
    const p=load(n)
    const source=fs.readFileSync(path.join(__dirname,'../miniprogram/pages/'+n+'/'+n+'.wxml'),'utf8')
    for (const m of source.matchAll(/bind\w+="(\w+)"/g)) assert.equal(typeof p[m[1]],'function',m[1])
  }
  load('result').training()
  assert.equal(target,'/pages/training/training')
  assert.ok(api.read('reference'))
  api.changeAccount('sample')
  assert.equal(api.read('reference'),undefined)
  api.changeAccount('first')
  const p=load('training')
  hold=r=>{p.onUnload(); r.success({statusCode:200,data:{profile:'first',token:'test-session'}})}
  await p.onShow()
  assert.equal(p.data.plan,null)
  hold=null
  api.changeAccount('first')
})
test('network error + preserve 409 and authorization + reject late response', async()=>{
  offline=true
  const p=load('training')
  await p.onShow()
  assert.ok(p.data.error.includes('本地演示'))
  offline=false
  hold=r=>r.success(r.url.endsWith('session')?{statusCode:200,data:{profile:'first',token:'fake-runtime'}}:
    {statusCode:409,data:{detail:'冲突'}})
  await assert.rejects(api.request('/adjustments','POST',{},'sample-id'),e=>e.status===409)
  const h=requests.at(-1).header
  assert.equal(h.Authorization,'Bearer fake-runtime')
  assert.equal(h['Idempotency-Key'],'sample-id')
  hold=r=>{api.changeAccount('sample'); r.success({statusCode:200,data:{}})}
  await assert.rejects(api.request('/plans/current'),e=>e.status===-1)
  hold=null
  api.changeAccount('first')
})
test('polling uses 1,2,3 then cap and stop after 20 seconds',async()=>{
  const realTimer=global.setTimeout, now=Date.now
  const times=[]
  let ms=0
  try {
    global.setTimeout=(fn,wait)=>{ times.push(wait);ms+=wait; queueMicrotask(fn);return 0 }
    Date.now=()=>ms
    hold=r=>r.success({statusCode:200,data:r.url.endsWith('session')?{profile:'first',token:'mock'}:{status:'PENDING'}})
    const p=load('training')
    p.visible=true;p.who=api.identity();p.generation=1
    api.save('draft','test')
    p.watch('test',1,1)
    for(let i=0;i<120;i++) await Promise.resolve()
    assert.deepEqual(times,[1000,2000,3000,3000,3000,3000,3000,2000])
    assert.equal(p.data.deadline,true)
    p.onHide()
  } finally {
    global.setTimeout=realTimer;Date.now=now;hold=null;api.changeAccount('first')
  }
})
test('native Page -> loopback FastAPI -> Java -> SQLite', {skip:!port},async()=>{
  const p=load('training')
  await p.onShow()
  assert.equal(p.data.plan,null)
  p.edit()
  await p.saveForm()
  assert.equal((await shown(p)).baseVersion,0)
  await Promise.all([p.confirm(),p.confirm()])
  assert.equal(p.data.plan.version,1)
  p.practice(event({block:p.data.cards[0].block}))
  assert.ok(target.includes('blockId=A1'))
  const practice=load('practice')
  practice.onLoad(Object.fromEntries(new URLSearchParams(target.split('?')[1])))
  await practice.onShow()
  assert.equal(practice.data.task.skillId,'clear_fh')
  failRecord=true
  await practice.record()
  assert.equal(practice.data.saved,false)
  assert.equal(practice.data.retry,true)
  failRecord=false
  await Promise.all([practice.record(),practice.record()])
  assert.equal(practice.data.saved,true)
  const posts=requests.filter(r=>r.url.endsWith('/complete'))
  assert.equal(posts.length,2)
  assert.equal(posts[0].header['Idempotency-Key'],posts[1].header['Idempotency-Key'])
  assert.ok(!requests.some(r=>r.url.endsWith('/record')))
  practice.onUnload()
  await p.onShow()
  assert.equal(p.data.cards[0].whole,1)
  p.quick(event({text:'example'}))
  await p.send()
  p.onHide()
  await p.onShow()
  const proposal=await shown(p)
  assert.equal(proposal.diff.length,5)
  assert.deepEqual(proposal.daily.map(d=>d.used),[540,0,1080,0])
  assert.equal(p.data.plan.version,1)
  await p.cancel()
  await p.onShow()
  assert.equal(p.data.plan.version,1)
  await p.send()
  await shown(p)
  await Promise.all([p.confirm(),p.confirm()])
  assert.equal(p.data.plan.version,2)
  assert.equal(p.data.cards[0].whole,1)
  await p.switchAccount()
  assert.equal(p.data.plan.version,3)
  assert.equal(p.data.draft,null)
  load('result').training()
  await p.onShow()
  assert.equal(api.read('reference'),undefined)
  assert.ok(p.data.note.includes('未找到'))
  p.type({detail:{value:'如果剩下的高远球放周六，时间够吗？'}})
  await p.send()
  assert.equal((await shown(p)).confirmable,false)
  await p.confirm()
  assert.equal(p.data.plan.version,3)
  await p.cancel()
  p.edit()
  p.change({...event({group:'edits',index:0,field:'target'}),detail:{value:3}})
  await p.saveForm()
  assert.equal((await shown(p)).diff.length,2)
  await p.cancel()
  p.onUnload()
})
