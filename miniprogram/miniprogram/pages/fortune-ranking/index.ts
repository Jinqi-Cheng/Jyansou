import { getFortuneRanking } from "../../services/records"
import type { FortuneRankingPlayer } from "../../types/api"
import { ApiRequestError } from "../../utils/request"

interface FortuneRankingPlayerView extends FortuneRankingPlayer {
  fortuneDisplay: string
  fortuneClass: string
  winRateDisplay: string
  opponentAverageDisplay: string
  ownAverageDisplay: string
}

Page({
  data: {
    loading: false,
    errorMessage: "",
    players: [] as FortuneRankingPlayerView[],
  },

  onLoad() {
    void this.loadRanking()
  },

  onPullDownRefresh() {
    void this.loadRanking(true)
  },

  async loadRanking(fromPullDown = false) {
    this.setData({ loading: true, errorMessage: "" })
    try {
      const response = await getFortuneRanking()
      this.setData({
        players: response.players.map((player) => ({
          ...player,
          fortuneDisplay: player.fortune_value.toFixed(1),
          fortuneClass:
            player.fortune_value > 0
              ? "fortune-positive"
              : player.fortune_value < 0
                ? "fortune-negative"
                : "fortune-neutral",
          winRateDisplay: `${(player.win_rate * 100).toFixed(2)}%`,
          opponentAverageDisplay: player.opponent_average_rank.toFixed(2),
          ownAverageDisplay: player.own_average_rank.toFixed(2),
        })),
      })
    } catch (error) {
      if (error instanceof ApiRequestError && error.statusCode === 401) {
        wx.switchTab({ url: "/pages/profile/index" })
        return
      }
      this.setData({
        errorMessage: error instanceof Error ? error.message : "福星榜加载失败。",
      })
    } finally {
      this.setData({ loading: false })
      if (fromPullDown) wx.stopPullDownRefresh()
    }
  },

  handleRetry() {
    void this.loadRanking()
  },

  handlePlayerTap(event: WechatMiniprogram.BaseEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    if (!playerId) return
    wx.navigateTo({
      url: `/pages/player-record/index?playerId=${encodeURIComponent(playerId)}`,
    })
  },
})
