const config = require('./config')
let profile = 'first'
let bearer = ''
let epoch = 0
let opening = null
const key = () => Date.now().toString(36) + '-' + Math.random().toString(36).slice(2)
const account = () => profile
const identity = () => profile + '/' + epoch
const storage = name => 'evosmash-demo/' + profile + '/' + name
const read = name => wx.getStorageSync(storage(name))
function save(name, value) {
  if (value == null) wx.removeStorageSync(storage(name))
  else wx.setStorageSync(storage(name), value)
}
function changeAccount(next) {
  if (!['first', 'sample'].includes(next)) return
  for (const k of ['reference','draft','submit','confirm','practice']) save(k, null)
  epoch++
  bearer = ''
  opening = null
  profile = next
}
function send(path, method, data, id, timeout) {
  const header = { 'Content-Type': 'application/json' }
  if (bearer) header.Authorization = 'Bearer ' + bearer
  if (id) header['Idempotency-Key'] = id
  return new Promise((resolve, reject) => {
    wx.request({url: config.baseURL + path, method, data, header, timeout: Math.min(timeout || 8000, 8000),
      success(r) {
        if (r.statusCode >= 200 && r.statusCode < 300) resolve(r.data)
        else reject({ status: r.statusCode, message: (r.data && r.data.detail) || '服务暂不可用' })
      },
      fail() { reject({ status: 0, message: '未连上本地演示服务，请检查网络后重试。' }) }
    })
  })
}
async function request(path, method='GET', data=undefined, id=undefined, timeout=8000) {
  const who = identity()
  const stale = {status: -1, message: '演示账号已切换'}
  if (!config.enabled) throw {status: 403, message: '训练调整已关闭'}
  if (!bearer) {
    if (!opening) opening = send('/demo/session', 'POST', {profile}).then(r => {
      if (identity() !== who || r.profile !== profile) throw stale
      bearer = r.token
    }).finally(() => { if (identity() === who) opening = null })
    await opening
  }
  if (who !== identity()) throw stale
  try {
    const result = await send(path, method, data, id, timeout)
    if (who !== identity()) throw stale
    return result
  } catch (err) {
    if (identity() !== who) throw stale
    if (err.status === 401) bearer = ''
    throw err
  }
}
module.exports = { request, account, identity, changeAccount, read, save, key }
