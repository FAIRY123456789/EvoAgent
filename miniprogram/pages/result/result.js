const api=require('../../utils/api')
Page({
  training() {
    api.save('reference','DEMO_UNVERIFIED')
    wx.switchTab({url:'/pages/training/training'})
  }
})
