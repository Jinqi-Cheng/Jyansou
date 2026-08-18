import { API_BASE_URL } from "./config"
import { getAccessToken } from "./utils/request"

App<IAppOption>({
  globalData: {
    apiBaseUrl: API_BASE_URL,
  },

  onShow() {
    if (getAccessToken()) return
    setTimeout(() => {
      const pages = getCurrentPages()
      const currentPage = pages[pages.length - 1]
      if (currentPage?.route === "pages/profile/index") return
      wx.switchTab({ url: "/pages/profile/index" })
    }, 0)
  },
})
