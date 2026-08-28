import { checkIn, checkOut, getAttendance } from "../../services/attendance"
import { getMe } from "../../services/player"
import { getCurrentMatch } from "../../services/matches"
import type {
  AttendanceResponse,
  AttendanceStatus,
  MatchResponse,
} from "../../types/api"
import { showLoginPrompt } from "../../utils/login-prompt"
import { ApiRequestError, getAccessToken } from "../../utils/request"


function scanQrCode(): Promise<string> {
  return new Promise((resolve, reject) => {
    wx.scanCode({
      scanType: ["qrCode"],
      success: (result) => resolve(result.result),
      fail: reject,
    })
  })
}

function isScanCancelled(error: unknown): boolean {
  return Boolean(
    error
    && typeof error === "object"
    && "errMsg" in error
    && String(error.errMsg).includes("cancel"),
  )
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "操作失败，请稍后重试。"
}

Page({
  data: {
    isGuest: true,
    hasActiveMatch: false,
    attendanceStatus: "CHECKED_OUT" as AttendanceStatus,
    isCheckedIn: false,
    attendanceLoading: true,
    actionLoading: false,
    currentVenueName: "",
    currentMatch: null as MatchResponse | null,
  },

  async onShow() {
    if (!getAccessToken()) {
      this.setData({
        isGuest: true,
        hasActiveMatch: false,
        attendanceStatus: "CHECKED_OUT",
        isCheckedIn: false,
        attendanceLoading: false,
        actionLoading: false,
        currentVenueName: "",
        currentMatch: null,
      })
      return
    }
    this.setData({ isGuest: false, attendanceLoading: true })
    try {
      const [me, currentMatch] = await Promise.all([getMe(), getCurrentMatch()])
      if (me.status !== "ACTIVE") {
        wx.switchTab({ url: "/pages/profile/index" })
        return
      }
      this.setData({
        attendanceStatus: me.attendance_status,
        isCheckedIn: me.attendance_status === "CHECKED_IN",
        attendanceLoading: false,
        currentVenueName: me.current_venue?.name || "",
        currentMatch,
        hasActiveMatch: Boolean(currentMatch),
      })
    } catch {
      if (!getAccessToken()) {
        wx.switchTab({ url: "/pages/profile/index" })
        return
      }
      this.setData({ attendanceLoading: false })
      wx.showToast({ title: "在场状态加载失败", icon: "none" })
    }
  },

  applyAttendance(response: AttendanceResponse) {
    this.setData({
      attendanceStatus: response.status,
      isCheckedIn: response.status === "CHECKED_IN",
    })
  },

  showAttendanceSuccess(checkingOut: boolean, response: AttendanceResponse) {
    const visit = response.visit
    const content = checkingOut
      ? `出场时间：${visit?.checked_out_at_display || "-"}\n在场时间：${visit?.duration_display || "00小时00分钟"}`
      : `入场时间：${visit?.checked_in_at_display || "-"}`
    wx.showModal({
      title: checkingOut ? "出场成功！" : "入场成功！",
      content,
      showCancel: false,
    })
  },

  async handleAttendanceAction() {
    if (this.data.isGuest) {
      showLoginPrompt()
      return
    }
    if (this.data.actionLoading || this.data.attendanceLoading) return
    const checkingOut = this.data.isCheckedIn
    let qrCode = ""

    try {
      qrCode = await scanQrCode()
    } catch (error) {
      if (isScanCancelled(error)) return
      wx.showModal({
        title: "无法扫码",
        content: "请在微信设置中允许使用相机后重试。",
        showCancel: false,
      })
      return
    }

    this.setData({ actionLoading: true })
    try {
      const response = checkingOut
        ? await checkOut(qrCode)
        : await checkIn(qrCode)
      this.applyAttendance(response)
      this.showAttendanceSuccess(checkingOut, response)
    } catch (error) {
      if (error instanceof ApiRequestError && error.code === "network_error") {
        try {
          const reconciled = await getAttendance()
          const requestReachedServer = checkingOut
            ? reconciled.status === "CHECKED_OUT"
            : reconciled.status === "CHECKED_IN"
          if (requestReachedServer) {
            this.applyAttendance(reconciled)
            this.showAttendanceSuccess(checkingOut, reconciled)
            return
          }
        } catch {
          // Keep the original network error when status reconciliation also fails.
        }
      }
      wx.showModal({
        title: checkingOut ? "出场失败" : "入场失败",
        content: errorMessage(error),
        showCancel: false,
      })
    } finally {
      this.setData({ actionLoading: false })
    }
  },

  handlePrimaryAction() {
    if (this.data.isGuest) {
      showLoginPrompt()
      return
    }
    if (this.data.currentMatch) {
      wx.navigateTo({
        url: `/pages/current-match/index?matchId=${this.data.currentMatch.id}`,
      })
      return
    }
    wx.navigateTo({ url: "/pages/start-match/index" })
  },
})
