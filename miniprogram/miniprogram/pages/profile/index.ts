import { loginWithWeChat } from "../../services/auth"
import { getMe } from "../../services/player"
import type { MeResponse } from "../../types/api"
import {
  ApiRequestError,
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "../../utils/request"

const STATUS_TEXT: Record<MeResponse["status"], string> = {
  ACTIVE: "正常",
  PENDING_LEGACY_RATING: "历史段位待录入",
  DISABLED: "已停用",
}

Page({
  data: {
    loading: false,
    loggingIn: false,
    hasToken: false,
    registrationRequired: false,
    registrationToken: "",
    errorMessage: "",
    me: null as MeResponse | null,
    statusText: "",
  },

  onShow() {
    void this.loadProfile()
  },

  onPullDownRefresh() {
    void this.loadProfile(true)
  },

  async loadProfile(fromPullDown = false) {
    const hasToken = Boolean(getAccessToken())
    this.setData({
      hasToken,
      loading: hasToken,
      errorMessage: "",
      ...(!hasToken ? { me: null, statusText: "" } : {}),
    })

    if (!hasToken) {
      if (fromPullDown) wx.stopPullDownRefresh()
      return
    }

    try {
      const me = await getMe()
      this.setData({
        me,
        statusText: STATUS_TEXT[me.status],
      })
    } catch (error) {
      const message =
        error instanceof ApiRequestError ? error.message : "玩家资料加载失败。"
      this.setData({
        hasToken: Boolean(getAccessToken()),
        errorMessage: message,
      })
    } finally {
      this.setData({ loading: false })
      if (fromPullDown) wx.stopPullDownRefresh()
    }
  },

  handleRetry() {
    if (getAccessToken()) {
      void this.loadProfile()
      return
    }
    void this.handleWechatLogin()
  },

  async handleWechatLogin() {
    this.setData({ loggingIn: true, errorMessage: "" })
    try {
      const result = await loginWithWeChat()
      if (result.registered) {
        setAccessToken(result.access_token)
        this.setData({
          hasToken: true,
          registrationRequired: false,
          registrationToken: "",
        })
        await this.loadProfile()
        return
      }

      this.setData({
        registrationRequired: true,
        registrationToken: result.registration_token,
      })
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "微信登录失败，请重新尝试。"
      this.setData({ errorMessage: message })
    } finally {
      this.setData({ loggingIn: false })
    }
  },

  handleLogout() {
    clearAccessToken()
    this.setData({
      hasToken: false,
      registrationRequired: false,
      registrationToken: "",
      errorMessage: "",
      me: null,
      statusText: "",
    })
    wx.showToast({ title: "本地测试登录已退出", icon: "none" })
  },
})
