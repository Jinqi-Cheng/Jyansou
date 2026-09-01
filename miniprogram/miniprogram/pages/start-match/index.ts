import { createMatch, getCurrentMatch, searchPlayers } from "../../services/matches"
import { getMe } from "../../services/player"
import { getHistoricalRecords } from "../../services/records"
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

interface RecentPlayerShortcut {
  player_id: string
  selected: boolean
}

const EMPTY_SEATS: SeatSlot[] = [
  { seat: "EAST", name: "东", playerId: "" },
  { seat: "SOUTH", name: "南", playerId: "" },
  { seat: "WEST", name: "西", playerId: "" },
  { seat: "NORTH", name: "北", playerId: "" },
]

let playerSearchTimer: number | undefined
let playerSearchRequestId = 0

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
    playerSlots: [null, null, null, null] as Array<PlayerSummary | null>,
    selectedPlayers: [] as PlayerSummary[],
    slotKeywords: ["", "", "", ""],
    activeSearchSlotIndex: -1,
    searchResults: [] as PlayerSummary[],
    searching: false,
    searchHint: "",
    recentPlayers: [] as RecentPlayerShortcut[],
    recentPlayersLoading: false,
    addingRecentPlayerId: "",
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
        playerSlots: [self, null, null, null],
        selectedPlayers: [self],
        loading: false,
      })
      this.updateCanStart()
      void this.loadRecentPlayers(me.player_id)
    } catch (error) {
      wx.showModal({
        title: "无法开桌",
        content: error instanceof Error ? error.message : "玩家状态加载失败。",
        showCancel: false,
        success: () => wx.navigateBack(),
      })
    }
  },

  onUnload() {
    if (playerSearchTimer !== undefined) {
      clearTimeout(playerSearchTimer)
      playerSearchTimer = undefined
    }
    playerSearchRequestId += 1
  },

  handleSlotSearchFocus(event: WechatMiniprogram.BaseEvent) {
    const slotIndex = Number(event.currentTarget.dataset.slotIndex)
    if (!Number.isInteger(slotIndex) || this.data.playerSlots[slotIndex]) return
    if (playerSearchTimer !== undefined) {
      clearTimeout(playerSearchTimer)
      playerSearchTimer = undefined
    }
    playerSearchRequestId += 1
    const keyword = this.data.slotKeywords[slotIndex].trim()
    this.setData({
      activeSearchSlotIndex: slotIndex,
      searchResults: [],
      searchHint: "",
      searching: false,
    })
    if (keyword) this.schedulePlayerSearch(keyword, slotIndex)
  },

  handleSlotKeywordInput(event: InputEvent) {
    const slotIndex = Number(event.currentTarget.dataset.slotIndex)
    const value = event.detail.value
    if (!Number.isInteger(slotIndex) || this.data.playerSlots[slotIndex]) return value
    const slotKeywords = [...this.data.slotKeywords]
    slotKeywords[slotIndex] = value
    this.setData({
      slotKeywords,
      activeSearchSlotIndex: slotIndex,
      searchResults: [],
      searchHint: "",
      searching: false,
    })

    const keyword = value.trim()
    if (!keyword) {
      if (playerSearchTimer !== undefined) clearTimeout(playerSearchTimer)
      playerSearchTimer = undefined
      playerSearchRequestId += 1
      this.setData({ searching: false })
      return value
    }
    this.schedulePlayerSearch(keyword, slotIndex)
    return value
  },

  schedulePlayerSearch(keyword: string, slotIndex: number) {
    if (playerSearchTimer !== undefined) clearTimeout(playerSearchTimer)
    const requestId = ++playerSearchRequestId
    playerSearchTimer = setTimeout(() => {
      playerSearchTimer = undefined
      void this.performPlayerSearch(keyword, slotIndex, requestId)
    }, 250)
  },

  async performPlayerSearch(keyword: string, slotIndex: number, requestId: number) {
    if (
      requestId !== playerSearchRequestId
      || this.data.activeSearchSlotIndex !== slotIndex
      || this.data.slotKeywords[slotIndex].trim() !== keyword
    ) return
    this.setData({ searching: true, searchHint: "" })
    try {
      const selectedIds = new Set(
        this.data.selectedPlayers.map((player) => player.player_id),
      )
      const results = await searchPlayers(keyword)
      if (
        requestId !== playerSearchRequestId
        || this.data.activeSearchSlotIndex !== slotIndex
        || this.data.slotKeywords[slotIndex].trim() !== keyword
      ) return
      const availableResults = results.filter(
        (player) => !selectedIds.has(player.player_id),
      )
      this.setData({
        searchResults: availableResults,
        searchHint: availableResults.length ? "" : "没有符合条件的已入场玩家",
      })
    } catch {
      if (requestId !== playerSearchRequestId) return
      this.setData({ searchResults: [], searchHint: "搜索失败，请稍后重试" })
    } finally {
      if (requestId === playerSearchRequestId) this.setData({ searching: false })
    }
  },

  async loadRecentPlayers(currentPlayerId: string) {
    this.setData({ recentPlayersLoading: true })
    try {
      const response = await getHistoricalRecords(1)
      const latestMatch = response.results[0]
      if (!latestMatch) {
        this.setData({ recentPlayers: [] })
        return
      }
      const selectedIds = new Set(
        this.data.selectedPlayers.map((player) => player.player_id),
      )
      const seenIds = new Set<string>()
      const recentPlayers = latestMatch.participants
        .filter((participant) => participant.player_id !== currentPlayerId)
        .filter((participant) => {
          const normalizedId = participant.player_id.toLowerCase()
          if (seenIds.has(normalizedId)) return false
          seenIds.add(normalizedId)
          return true
        })
        .map((participant) => ({
          player_id: participant.player_id,
          selected: selectedIds.has(participant.player_id),
        }))
      this.setData({ recentPlayers })
    } catch {
      // 最近同桌是快捷入口，读取失败时仍保留玩家 ID 搜索主流程。
      this.setData({ recentPlayers: [] })
    } finally {
      this.setData({ recentPlayersLoading: false })
    }
  },

  handleSelectPlayer(event: WechatMiniprogram.BaseEvent) {
    if (this.data.selectedPlayers.length >= 4) return
    const playerId = String(event.currentTarget.dataset.playerId || "")
    const player = this.data.searchResults.find((item) => item.player_id === playerId)
    if (!player) return
    this.addPlayer(player, Number(event.currentTarget.dataset.slotIndex))
  },

  addPlayer(player: PlayerSummary, preferredSlotIndex?: number) {
    if (
      this.data.selectedPlayers.length >= 4
      || this.data.selectedPlayers.some((item) => item.player_id === player.player_id)
    ) return
    const playerSlots = [...this.data.playerSlots]
    const preferredSlotIsEmpty =
      preferredSlotIndex !== undefined
      && Number.isInteger(preferredSlotIndex)
      && preferredSlotIndex >= 0
      && preferredSlotIndex < playerSlots.length
      && playerSlots[preferredSlotIndex] === null
    const targetSlotIndex = preferredSlotIsEmpty
      ? preferredSlotIndex
      : playerSlots.findIndex((item) => item === null)
    if (targetSlotIndex === -1) return
    playerSlots[targetSlotIndex] = player
    const selectedPlayers = playerSlots.filter(
      (item): item is PlayerSummary => item !== null,
    )
    const slotKeywords = [...this.data.slotKeywords]
    slotKeywords[targetSlotIndex] = ""
    if (playerSearchTimer !== undefined) {
      clearTimeout(playerSearchTimer)
      playerSearchTimer = undefined
    }
    playerSearchRequestId += 1
    this.setData({
      playerSlots,
      selectedPlayers,
      slotKeywords,
      activeSearchSlotIndex: -1,
      searchResults: [],
      searchHint: "",
      searching: false,
      recentPlayers: this.data.recentPlayers.map((item) =>
        item.player_id === player.player_id ? { ...item, selected: true } : item,
      ),
    })
    this.updateCanStart()
  },

  async handleSelectRecentPlayer(event: WechatMiniprogram.BaseEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    if (
      !playerId
      || this.data.addingRecentPlayerId
      || this.data.selectedPlayers.length >= 4
      || this.data.selectedPlayers.some((item) => item.player_id === playerId)
    ) return

    this.setData({ addingRecentPlayerId: playerId })
    try {
      const results = await searchPlayers(playerId)
      const normalizedPlayerId = playerId.toLowerCase()
      const player = results.find(
        (item) => item.player_id.toLowerCase() === normalizedPlayerId,
      )
      if (!player) {
        wx.showModal({
          title: "暂时无法添加",
          content: `${playerId} 可能尚未入场、已在其他对局中，或当前不属于这个雀庄。`,
          showCancel: false,
        })
        return
      }
      this.addPlayer(player)
    } catch (error) {
      wx.showToast({
        title: error instanceof Error ? error.message : "添加失败",
        icon: "none",
      })
    } finally {
      this.setData({ addingRecentPlayerId: "" })
    }
  },

  handleRemovePlayer(event: WechatMiniprogram.BaseEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    const playerSlots = this.data.playerSlots.map((item) =>
      item?.player_id === playerId ? null : item,
    )
    const selectedPlayers = playerSlots.filter(
      (item): item is PlayerSummary => item !== null,
    )
    if (playerSearchTimer !== undefined) {
      clearTimeout(playerSearchTimer)
      playerSearchTimer = undefined
    }
    playerSearchRequestId += 1
    this.setData({
      playerSlots,
      selectedPlayers,
      activeSearchSlotIndex: -1,
      searchResults: [],
      searchHint: "",
      searching: false,
      recentPlayers: this.data.recentPlayers.map((item) =>
        item.player_id === playerId ? { ...item, selected: false } : item,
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
