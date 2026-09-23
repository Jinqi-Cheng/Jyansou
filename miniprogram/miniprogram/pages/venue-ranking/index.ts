import { getVenueRanking } from "../../services/records"
import type { VenueRankingPlayer } from "../../types/api"
import { ApiRequestError } from "../../utils/request"

interface VenueRankingPlayerView extends VenueRankingPlayer {
  ptDisplay: string
  rDisplay: string
}

Page({
  data: {
    loading: false,
    errorMessage: "",
    targetPlayerId: "",
    venueName: "",
    players: [] as VenueRankingPlayerView[],
  },

  onLoad(options: Record<string, string | undefined>) {
    this.setData({ targetPlayerId: decodeURIComponent(options.playerId || "") })
    void this.loadRanking()
  },

  onPullDownRefresh() {
    void this.loadRanking(true)
  },

  async loadRanking(fromPullDown = false) {
    this.setData({ loading: true, errorMessage: "" })
    try {
      const response = await getVenueRanking(this.data.targetPlayerId || undefined)
      this.setData({
        venueName: response.venue.name,
        players: response.players.map((player) => ({
          ...player,
          ptDisplay: player.current_pt === null ? "—" : `${player.current_pt} PT`,
          rDisplay: Number(player.current_r).toFixed(2),
        })),
      })
    } catch (error) {
      if (error instanceof ApiRequestError && error.statusCode === 401) {
        wx.switchTab({ url: "/pages/profile/index" })
        return
      }
      this.setData({
        errorMessage: error instanceof Error ? error.message : "雀庄排名加载失败。",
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
