import { getRecordSummary } from "../../services/records"
import type { RecentPlacement } from "../../types/api"
import {
  buildRecordSummaryView,
  drawRankChart,
  type RecordSummaryView,
} from "../../utils/record-view"
import { showLoginPrompt } from "../../utils/login-prompt"
import { ApiRequestError, getAccessToken } from "../../utils/request"

Page({
  data: {
    isGuest: true,
    loading: false,
    errorMessage: "",
    summary: null as RecordSummaryView | null,
    recentPlacements: [] as RecentPlacement[],
  },

  onShow() {
    if (!getAccessToken()) {
      this.setData({
        isGuest: true,
        loading: false,
        errorMessage: "",
        summary: null,
        recentPlacements: [],
      })
      showLoginPrompt()
      return
    }
    this.setData({ isGuest: false })
    void this.loadSummary()
  },

  onPullDownRefresh() {
    if (this.data.isGuest) {
      wx.stopPullDownRefresh()
      showLoginPrompt()
      return
    }
    void this.loadSummary(true)
  },

  async loadSummary(fromPullDown = false) {
    this.setData({ loading: true, errorMessage: "" })
    try {
      const summary = await getRecordSummary()
      this.setData({
        summary: buildRecordSummaryView(summary),
        recentPlacements: summary.recent_placements,
      })
      setTimeout(() => drawRankChart(summary.recent_placements), 50)
    } catch (error) {
      if (
        error instanceof ApiRequestError &&
        (error.statusCode === 401 || error.statusCode === 403)
      ) {
        wx.switchTab({ url: "/pages/profile/index" })
        return
      }
      this.setData({
        errorMessage: error instanceof Error ? error.message : "战绩加载失败。",
      })
    } finally {
      this.setData({ loading: false })
      if (fromPullDown) wx.stopPullDownRefresh()
    }
  },

  handleRetry() {
    if (this.data.isGuest) {
      showLoginPrompt()
      return
    }
    void this.loadSummary()
  },

  handleViewHistory() {
    if (this.data.isGuest) {
      showLoginPrompt()
      return
    }
    wx.navigateTo({ url: "/pages/history/index" })
  },

  handleViewVenueRanking() {
    if (!this.data.summary?.hasVenue) {
      wx.showToast({ title: "请先选择雀庄", icon: "none" })
      return
    }
    wx.navigateTo({ url: "/pages/venue-ranking/index" })
  },

  handleViewFortuneRanking() {
    if (this.data.isGuest) {
      showLoginPrompt()
      return
    }
    wx.navigateTo({ url: "/pages/fortune-ranking/index" })
  },

  handleViewRatingRules() {
    wx.navigateTo({ url: "/pages/rating-rules/index" })
  },

  handleGuestLogin() {
    showLoginPrompt()
  },
})
