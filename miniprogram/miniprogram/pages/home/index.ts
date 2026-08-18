Page({
  data: {
    hasActiveMatch: false,
  },

  handlePrimaryAction() {
    wx.showToast({
      title: this.data.hasActiveMatch ? "进入对局功能待接入" : "开桌功能待接入",
      icon: "none",
    })
  },
})
