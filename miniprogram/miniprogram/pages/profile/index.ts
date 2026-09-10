import { loginWithWeChat, registerWithWeChat } from "../../services/auth"
import { getMe, useDefaultRating } from "../../services/player"
import { listVenues } from "../../services/venue"
import type { MeResponse, Venue } from "../../types/api"
import {
  ApiRequestError,
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "../../utils/request"

const STATUS_TEXT: Record<MeResponse["status"], string> = {
  ACTIVE: "正常",
  PENDING_LEGACY_RATING: "历史档案待确认",
  DISABLED: "已停用",
}

type ValueEvent = WechatMiniprogram.CustomEvent<{ value: string }>

const windowInfo = wx.getWindowInfo()
const menuButton = wx.getMenuButtonBoundingClientRect()
const statusBarHeight = windowInfo.statusBarHeight || 0
const navigationBarHeight =
  menuButton.height > 0
    ? (menuButton.top - statusBarHeight) * 2 + menuButton.height
    : 44

let pendingPollTimer: number | undefined

Page({
  data: {
    statusBarHeight,
    navigationBarHeight,
    navigationTotalHeight: statusBarHeight + navigationBarHeight,
    loading: false,
    loggingIn: false,
    registering: false,
    restoringAsNew: false,
    hasToken: false,
    registrationRequired: false,
    registrationToken: "",
    registrationChoiceMade: false,
    legacyMode: false,
    playerId: "",
    phone: "",
    venues: [] as Venue[],
    selectedVenueIndex: 0,
    venueSelected: false,
    errorMessage: "",
    me: null as MeResponse | null,
    statusText: "",
    showRecoveryForm: false,
    recoveryPlayerId: "",
    recoveryPhone: "",
  },

  onShow() {
    void this.loadProfile()
  },

  onHide() {
    this.stopPendingPolling()
  },

  onUnload() {
    this.stopPendingPolling()
  },

  onPullDownRefresh() {
    void this.loadProfile(true)
  },

  async loadProfile(fromPullDown = false, silent = false) {
    const hasToken = Boolean(getAccessToken())
    this.setData({
      hasToken,
      ...(!silent ? { loading: hasToken, errorMessage: "" } : {}),
      ...(!hasToken ? { me: null, statusText: "" } : {}),
    })

    if (!hasToken) {
      if (fromPullDown) wx.stopPullDownRefresh()
      return
    }

    try {
      const wasPending = this.data.me?.status === "PENDING_LEGACY_RATING"
      const me = await getMe()
      this.setData({ me, statusText: STATUS_TEXT[me.status] })
      if (me.status === "PENDING_LEGACY_RATING") {
        this.startPendingPolling()
      } else {
        this.stopPendingPolling()
        if (wasPending) {
          wx.showToast({ title: "历史档案已绑定", icon: "success" })
          wx.switchTab({ url: "/pages/home/index" })
        }
      }
    } catch (error) {
      if (silent) return
      const message =
        error instanceof ApiRequestError ? error.message : "玩家资料加载失败。"
      this.setData({
        hasToken: Boolean(getAccessToken()),
        errorMessage: message,
      })
    } finally {
      if (!silent) this.setData({ loading: false })
      if (fromPullDown) wx.stopPullDownRefresh()
    }
  },

  startPendingPolling() {
    if (pendingPollTimer !== undefined) return
    pendingPollTimer = setInterval(() => {
      void this.loadProfile(false, true)
    }, 5000)
  },

  stopPendingPolling() {
    if (pendingPollTimer === undefined) return
    clearInterval(pendingPollTimer)
    pendingPollTimer = undefined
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
          me: result.player,
          statusText: STATUS_TEXT[result.player.status],
        })
        if (result.player.status === "ACTIVE") {
          wx.switchTab({ url: "/pages/home/index" })
        } else {
          this.startPendingPolling()
        }
        return
      }

      this.setData({
        registrationRequired: true,
        registrationToken: result.registration_token,
        registrationChoiceMade: false,
        legacyMode: false,
        playerId: "",
        phone: "",
        errorMessage: "",
      })
      await this.loadVenues()
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "微信登录失败，请重新尝试。"
      this.setData({ errorMessage: message })
    } finally {
      this.setData({ loggingIn: false })
    }
  },

  async loadVenues() {
    try {
      const venues = await listVenues()
      this.setData({
        venues,
        selectedVenueIndex: 0,
        venueSelected: venues.length === 1,
      })
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "雀庄列表加载失败。"
      this.setData({ errorMessage: message })
    }
  },

  handlePlayerIdInput(event: ValueEvent) {
    this.setData({ playerId: event.detail.value })
  },

  handlePhoneInput(event: ValueEvent) {
    this.setData({ phone: event.detail.value })
  },

  handleRecoveryPlayerIdInput(event: ValueEvent) {
    this.setData({ recoveryPlayerId: event.detail.value })
  },

  handleRecoveryPhoneInput(event: ValueEvent) {
    this.setData({ recoveryPhone: event.detail.value })
  },

  handleVenueChange(event: ValueEvent) {
    this.setData({
      selectedVenueIndex: Number(event.detail.value),
      venueSelected: true,
    })
  },

  validateRegistration(isLegacyPlayer: boolean) {
    const playerId = this.data.playerId.trim()
    const phone = this.data.phone.trim()
    const venue = this.data.venueSelected
      ? this.data.venues[this.data.selectedVenueIndex]
      : undefined
    if (!isLegacyPlayer && !playerId) {
      this.setData({ errorMessage: "请先设置玩家 ID。" })
      return false
    }
    const phoneIsValid = isLegacyPlayer
      ? /^\d{11}$/.test(phone)
      : /^1[3-9]\d{9}$/.test(phone)
    if (!phoneIsValid) {
      this.setData({
        errorMessage: isLegacyPlayer
          ? "请输入原登记的 11 位号码。"
          : "请输入正确的 11 位中国大陆手机号。",
      })
      return false
    }
    if (!venue) {
      this.setData({ errorMessage: "请选择当前雀庄。" })
      return false
    }
    return true
  },

  handleChooseNewPlayer() {
    this.setData({
      registrationChoiceMade: true,
      legacyMode: false,
      playerId: "",
      phone: "",
      errorMessage: "",
    })
  },

  handleChooseLegacyPlayer() {
    this.setData({
      registrationChoiceMade: true,
      legacyMode: true,
      playerId: "",
      phone: "",
      errorMessage: "",
    })
  },

  handleNewPlayerRegistration() {
    if (!this.validateRegistration(false)) return
    const phone = this.data.phone.trim()
    wx.showModal({
      title: "请确认手机号",
      content: `手机号 ${phone} 将用于后台识别和查找，不会接收短信。请确认准确无误。`,
      confirmText: "确认注册",
      success: (result) => {
        if (result.confirm) void this.submitRegistration(false)
      },
    })
  },

  handleRegistrationBack() {
    if (this.data.registrationChoiceMade) {
      this.handleBackToRegistrationChoice()
      return
    }
    this.returnToLogin()
  },

  handleBackToRegistrationChoice() {
    this.setData({
      registrationChoiceMade: false,
      legacyMode: false,
      playerId: "",
      phone: "",
      errorMessage: "",
    })
  },

  returnToLogin(message = "") {
    this.setData({
      hasToken: false,
      registrationRequired: false,
      registrationToken: "",
      registrationChoiceMade: false,
      legacyMode: false,
      playerId: "",
      phone: "",
      venues: [],
      selectedVenueIndex: 0,
      venueSelected: false,
      errorMessage: "",
    })
    if (message) wx.showToast({ title: message, icon: "none" })
  },

  handleSubmitLegacyClaim() {
    if (!this.validateRegistration(true)) return
    wx.showModal({
      title: "确认认领历史档案？",
      content:
        "系统会用你以前登记的手机号匹配历史档案。提交后需要工作人员当面确认，期间不能参加对局。",
      confirmText: "提交",
      success: (result) => {
        if (result.confirm) void this.submitRegistration(true)
      },
    })
  },

  async submitRegistration(isLegacyPlayer: boolean) {
    const playerId = this.data.playerId.trim()
    const phone = this.data.phone.trim()
    const venue = this.data.venueSelected
      ? this.data.venues[this.data.selectedVenueIndex]
      : undefined
    if (!this.validateRegistration(isLegacyPlayer) || !venue) return

    this.setData({ registering: true, errorMessage: "" })
    try {
      const result = await registerWithWeChat({
        registration_token: this.data.registrationToken,
        ...(!isLegacyPlayer ? { player_id: playerId } : {}),
        phone,
        venue_id: venue.id,
        is_legacy_player: isLegacyPlayer,
      })
      setAccessToken(result.access_token)
      this.setData({
        hasToken: true,
        registrationRequired: false,
        registrationToken: "",
        registrationChoiceMade: false,
        legacyMode: false,
        playerId: "",
        phone: "",
        me: result.player,
        statusText: STATUS_TEXT[result.player.status],
      })
      if (result.player.status === "PENDING_LEGACY_RATING") {
        this.startPendingPolling()
        return
      }
      wx.showToast({ title: "注册成功", icon: "success" })
      wx.switchTab({ url: "/pages/home/index" })
    } catch (error) {
      if (
        error instanceof ApiRequestError &&
        error.code === "registration_session_invalid"
      ) {
        this.returnToLogin("登录已过期，请重新登录")
        return
      }
      const message =
        error instanceof Error ? error.message : "注册失败，请重新尝试。"
      this.setData({ errorMessage: message })
    } finally {
      this.setData({ registering: false })
    }
  },

  handleUseDefaultRating() {
    this.setData({ showRecoveryForm: true, errorMessage: "" })
  },

  handleCancelRecovery() {
    this.setData({ showRecoveryForm: false, errorMessage: "" })
  },

  handleConfirmRecovery() {
    const playerId = this.data.recoveryPlayerId.trim()
    const phone = this.data.recoveryPhone.trim()
    if (!playerId) {
      this.setData({ errorMessage: "请设置一个新的玩家 ID。" })
      return
    }
    if (!/^1[3-9]\d{9}$/.test(phone)) {
      this.setData({ errorMessage: "请输入正确的 11 位中国大陆手机号。" })
      return
    }
    wx.showModal({
      title: "确认改为新玩家？",
      content: `将放弃当前历史档案认领，使用手机号 ${phone} 和新玩家默认值开始。`,
      confirmText: "确认更改",
      success: (result) => {
        if (result.confirm) void this.restoreAsNewPlayer(playerId, phone)
      },
    })
  },

  async restoreAsNewPlayer(playerId: string, phone: string) {
    this.setData({ restoringAsNew: true, errorMessage: "" })
    try {
      const me = await useDefaultRating({ player_id: playerId, phone })
      this.stopPendingPolling()
      this.setData({
        me,
        statusText: STATUS_TEXT[me.status],
        showRecoveryForm: false,
        recoveryPlayerId: "",
        recoveryPhone: "",
      })
      wx.showToast({ title: "已按新玩家启用", icon: "success" })
      wx.switchTab({ url: "/pages/home/index" })
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "状态更新失败，请重新尝试。"
      this.setData({ errorMessage: message })
    } finally {
      this.setData({ restoringAsNew: false })
    }
  },

  handleLogout() {
    this.stopPendingPolling()
    clearAccessToken()
    this.setData({
      hasToken: false,
      registrationRequired: false,
      registrationToken: "",
      registrationChoiceMade: false,
      legacyMode: false,
      playerId: "",
      phone: "",
      venues: [],
      selectedVenueIndex: 0,
      venueSelected: false,
      errorMessage: "",
      me: null,
      statusText: "",
      showRecoveryForm: false,
      recoveryPlayerId: "",
      recoveryPhone: "",
    })
    wx.showToast({ title: "已退出登录", icon: "none" })
  },
})
