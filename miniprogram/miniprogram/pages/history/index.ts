import { getHistoricalRecords, getRecordSummary } from "../../services/records"
import type { MatchParticipant, MatchRecord } from "../../types/api"
import { ApiRequestError, getAccessToken } from "../../utils/request"

interface ParticipantView extends MatchParticipant {
  scoreText: string
}

interface MatchRecordView {
  id: string
  title: string
  participants: ParticipantView[]
  ptChange: string
  rChange: string
}

function formatDate(value: string): string {
  const date = new Date(value)
  const pad = (part: number) => `${part}`.padStart(2, "0")
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function formatChange(value: number | string | null, digits = 0): string {
  if (value === null) return "—"
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return "—"
  const formatted = digits ? parsed.toFixed(digits) : `${parsed}`
  return parsed > 0 ? `+${formatted}` : formatted
}

function buildRecordView(record: MatchRecord, currentPlayerId: string): MatchRecordView {
  const currentPlayer = record.participants.find(
    (participant) => participant.player_id === currentPlayerId,
  )
  return {
    id: record.id,
    title: `对局${formatDate(record.started_at)}`,
    participants: record.participants.map((participant) => ({
      ...participant,
      scoreText:
        participant.final_score === null
          ? "—"
          : participant.final_score.toLocaleString("zh-CN"),
    })),
    ptChange: formatChange(currentPlayer?.pt_delta ?? null),
    rChange: formatChange(currentPlayer?.r_delta ?? null, 2),
  }
}

Page({
  data: {
    loading: false,
    loadingMore: false,
    errorMessage: "",
    records: [] as MatchRecordView[],
    currentPlayerId: "",
    page: 1,
    hasMore: false,
  },

  onLoad() {
    if (!getAccessToken()) {
      wx.switchTab({ url: "/pages/profile/index" })
      return
    }
    void this.loadFirstPage()
  },

  onPullDownRefresh() {
    void this.loadFirstPage(true)
  },

  onReachBottom() {
    if (this.data.hasMore && !this.data.loadingMore) void this.loadMore()
  },

  async loadFirstPage(fromPullDown = false) {
    this.setData({ loading: true, errorMessage: "" })
    try {
      const [summary, response] = await Promise.all([
        getRecordSummary(),
        getHistoricalRecords(1),
      ])
      this.setData({
        currentPlayerId: summary.player_id,
        records: response.results.map((record) =>
          buildRecordView(record, summary.player_id),
        ),
        page: 1,
        hasMore: Boolean(response.next),
      })
    } catch (error) {
      this.handleLoadError(error)
    } finally {
      this.setData({ loading: false })
      if (fromPullDown) wx.stopPullDownRefresh()
    }
  },

  async loadMore() {
    const nextPage = this.data.page + 1
    this.setData({ loadingMore: true })
    try {
      const response = await getHistoricalRecords(nextPage)
      this.setData({
        records: this.data.records.concat(
          response.results.map((record) =>
            buildRecordView(record, this.data.currentPlayerId),
          ),
        ),
        page: nextPage,
        hasMore: Boolean(response.next),
      })
    } catch (error) {
      this.handleLoadError(error)
    } finally {
      this.setData({ loadingMore: false })
    }
  },

  handleLoadError(error: unknown) {
    if (
      error instanceof ApiRequestError &&
      (error.statusCode === 401 || error.statusCode === 403)
    ) {
      wx.switchTab({ url: "/pages/profile/index" })
      return
    }
    this.setData({
      errorMessage: error instanceof Error ? error.message : "历史对局加载失败。",
    })
  },

  handleBack() {
    wx.navigateBack()
  },

  handleRetry() {
    void this.loadFirstPage()
  },

  handlePlayerTap(event: WechatMiniprogram.BaseEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    if (!playerId) return
    wx.navigateTo({
      url: `/pages/player-record/index?playerId=${encodeURIComponent(playerId)}`,
    })
  },
})
