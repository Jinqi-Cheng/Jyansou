import { getRecordSummary } from "../../services/records"
import type { RecentPlacement } from "../../types/api"
import {
  buildRecordSummaryView,
  drawRankChart,
  type RecordSummaryView,
} from "../../utils/record-view"
import { ApiRequestError, getAccessToken } from "../../utils/request"

Page({
  data: {
    playerId: "",
    loading: false,
    errorMessage: "",
    summary: null as RecordSummaryView | null,
    recentPlacements: [] as RecentPlacement[],
  },

  onLoad(options: Record<string, string | undefined>) {
    const playerId = decodeURIComponent(options.playerId || "")
    if (!playerId) {
      this.setData({ errorMessage: "缺少目标玩家 ID。" })
      return
    }
    this.setData({ playerId })
    if (!getAccessToken()) {
      wx.switchTab({ url: "/pages/profile/index" })
      return
    }
    void this.loadSummary()
  },

  onPullDownRefresh() {
    void this.loadSummary(true)
  },

  async loadSummary(fromPullDown = false) {
    this.setData({ loading: true, errorMessage: "" })
    try {
      const summary = await getRecordSummary(this.data.playerId)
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
        errorMessage: error instanceof Error ? error.message : "玩家战绩加载失败。",
      })
    } finally {
      this.setData({ loading: false })
      if (fromPullDown) wx.stopPullDownRefresh()
    }
  },

  handleRetry() {
    void this.loadSummary()
  },

  handleViewVenueRanking() {
    if (!this.data.summary?.hasVenue) {
      wx.showToast({ title: "该玩家暂未选择雀庄", icon: "none" })
      return
    }
    wx.navigateTo({
      url: `/pages/venue-ranking/index?playerId=${encodeURIComponent(this.data.playerId)}`,
    })
  },
})
