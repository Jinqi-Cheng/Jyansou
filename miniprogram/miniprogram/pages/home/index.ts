import { getMe } from "../../services/player"
import { getAccessToken } from "../../utils/request"

Page({
  data: {
    hasActiveMatch: false,
  },

  async onShow() {
    if (!getAccessToken()) {
      wx.switchTab({ url: "/pages/profile/index" })
      return
    }
    try {
      const me = await getMe()
      if (me.status !== "ACTIVE") {
        wx.switchTab({ url: "/pages/profile/index" })
      }
    } catch {
      if (!getAccessToken()) {
        wx.switchTab({ url: "/pages/profile/index" })
      }
    }
  },

  handlePrimaryAction() {
    wx.showToast({
      title: "功能即将开放",
      icon: "none",
    })
  },
})
