import { createMatch, getCurrentMatch, searchPlayers } from "../../services/matches"
import { getMe } from "../../services/player"
import type {
  MatchParticipant,
  MatchSeat,
  PlayerSummary,
} from "../../types/api"

type InputEvent = WechatMiniprogram.CustomEvent<{ value: string }>
type PickerEvent = WechatMiniprogram.CustomEvent<{ value: string }>
type CheckboxEvent = WechatMiniprogram.CustomEvent<{ value: string[] }>

interface SeatSlot {
  seat: MatchSeat
  name: string
  playerId: string
}

const EMPTY_SEATS: SeatSlot[] = [
  { seat: "EAST", name: "东", playerId: "" },
  { seat: "SOUTH", name: "南", playerId: "" },
  { seat: "WEST", name: "西", playerId: "" },
  { seat: "NORTH", name: "北", playerId: "" },
]

function seatSummary(participants: MatchParticipant[]): string {
  const order: MatchSeat[] = ["EAST", "SOUTH", "WEST", "NORTH"]
  return [...participants]
    .sort((a, b) => order.indexOf(a.seat) - order.indexOf(b.seat))
    .map((item) => `${item.seat_name}：${item.player_id}`)
    .join("\n")
}

Page({
  data: {
    loading: true,
    submitting: false,
    currentPlayerId: "",
    selectedPlayers: [] as PlayerSummary[],
    keyword: "",
    searchResults: [] as PlayerSummary[],
    searching: false,
    automaticSeating: true,
    seatSlots: EMPTY_SEATS.map((item) => ({ ...item })),
    canStart: false,
  },

  async onLoad() {
    try {
      const [me, currentMatch] = await Promise.all([getMe(), getCurrentMatch()])
      if (currentMatch) {
        wx.redirectTo({
          url: `/pages/current-match/index?matchId=${currentMatch.id}`,
        })
        return
      }
      if (me.status !== "ACTIVE" || me.attendance_status !== "CHECKED_IN") {
        wx.showModal({
          title: "无法开桌",
          content: "完成注册或历史数据迁移并入场后才能开始对局。",
          showCancel: false,
          success: () => wx.navigateBack(),
        })
        return
      }
      const self = { player_id: me.player_id, status: me.status }
      this.setData({
        currentPlayerId: me.player_id,
        selectedPlayers: [self],
        loading: false,
      })
      this.updateCanStart()
    } catch (error) {
      wx.showModal({
        title: "无法开桌",
        content: error instanceof Error ? error.message : "玩家状态加载失败。",
        showCancel: false,
        success: () => wx.navigateBack(),
      })
    }
  },

  handleKeywordInput(event: InputEvent) {
    this.setData({ keyword: event.detail.value })
  },

  async handleSearch() {
    const keyword = this.data.keyword.trim()
    if (!keyword || this.data.searching) return
    this.setData({ searching: true })
    try {
      const selectedIds = new Set(
        this.data.selectedPlayers.map((player) => player.player_id),
      )
      const results = await searchPlayers(keyword)
      this.setData({
        searchResults: results.filter((player) => !selectedIds.has(player.player_id)),
      })
    } catch (error) {
      wx.showToast({
        title: error instanceof Error ? error.message : "搜索失败",
        icon: "none",
      })
    } finally {
      this.setData({ searching: false })
    }
  },

  handleSelectPlayer(event: WechatMiniprogram.BaseEvent) {
    if (this.data.selectedPlayers.length >= 4) return
    const playerId = String(event.currentTarget.dataset.playerId || "")
    const player = this.data.searchResults.find((item) => item.player_id === playerId)
    if (!player || this.data.selectedPlayers.some((item) => item.player_id === playerId)) {
      return
    }
    this.setData({
      selectedPlayers: [...this.data.selectedPlayers, player],
      searchResults: this.data.searchResults.filter(
        (item) => item.player_id !== playerId,
      ),
      keyword: "",
    })
    this.updateCanStart()
  },

  handleRemovePlayer(event: WechatMiniprogram.BaseEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    this.setData({
      selectedPlayers: this.data.selectedPlayers.filter(
        (item) => item.player_id !== playerId,
      ),
      seatSlots: this.data.seatSlots.map((slot) =>
        slot.playerId === playerId ? { ...slot, playerId: "" } : slot,
      ),
    })
    this.updateCanStart()
  },

  handleAutomaticChange(event: CheckboxEvent) {
    this.setData({ automaticSeating: event.detail.value.includes("automatic") })
    this.updateCanStart()
  },

  handleSeatChange(event: PickerEvent) {
    const seat = String(event.currentTarget.dataset.seat) as MatchSeat
    const selectedIndex = Number(event.detail.value)
    const player = this.data.selectedPlayers[selectedIndex]
    if (!player) return
    const duplicate = this.data.seatSlots.find(
      (slot) => slot.seat !== seat && slot.playerId === player.player_id,
    )
    if (duplicate) {
      wx.showToast({ title: `${player.player_id} 已分配到${duplicate.name}家`, icon: "none" })
      return
    }
    this.setData({
      seatSlots: this.data.seatSlots.map((slot) =>
        slot.seat === seat ? { ...slot, playerId: player.player_id } : slot,
      ),
    })
    this.updateCanStart()
  },

  updateCanStart() {
    const fourPlayers = this.data.selectedPlayers.length === 4
    const manualReady = this.data.seatSlots.every((slot) => Boolean(slot.playerId))
    this.setData({
      canStart: fourPlayers && (this.data.automaticSeating || manualReady),
    })
  },

  async handleStartMatch() {
    if (!this.data.canStart || this.data.submitting) return
    const players = this.data.selectedPlayers.map((player) => player.player_id)
    const seats = this.data.seatSlots.reduce<Record<string, MatchSeat>>(
      (result, slot) => {
        if (slot.playerId) result[slot.playerId] = slot.seat
        return result
      },
      {},
    )
    this.setData({ submitting: true })
    try {
      const match = await createMatch({
        players,
        automatic_seating: this.data.automaticSeating,
        ...(!this.data.automaticSeating ? { seats } : {}),
      })
      if (players.includes(this.data.currentPlayerId)) {
        wx.redirectTo({ url: `/pages/current-match/index?matchId=${match.id}` })
        return
      }
      wx.showModal({
        title: "对局已开始",
        content: seatSummary(match.participants),
        showCancel: false,
        confirmText: "好的",
        success: () => wx.switchTab({ url: "/pages/home/index" }),
      })
    } catch (error) {
      wx.showModal({
        title: "开桌失败",
        content: error instanceof Error ? error.message : "请刷新玩家后重试。",
        showCancel: false,
      })
    } finally {
      this.setData({ submitting: false })
    }
  },
})
