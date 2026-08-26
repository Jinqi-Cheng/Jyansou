import { getCurrentMatch, getMatch, submitScores } from "../../services/matches"
import { getMe } from "../../services/player"
import type { MatchParticipant, MatchResponse, MatchSeat } from "../../types/api"
import { ApiRequestError } from "../../utils/request"

type InputEvent = WechatMiniprogram.CustomEvent<{ value: string }>
type CheckboxEvent = WechatMiniprogram.CustomEvent<{ value: string[] }>

interface ScoreRow extends MatchParticipant {
  digits: string
  negative: boolean
  displayScore: string
  previewRank: number
}

const SEAT_PRIORITY: Record<MatchSeat, number> = {
  EAST: 0,
  SOUTH: 1,
  WEST: 2,
  NORTH: 3,
}

function formatScore(value: number): string {
  return value.toLocaleString("zh-CN")
}

function scoreOf(row: ScoreRow): number | null {
  if (!row.digits) return null
  const value = Number(row.digits) * 100
  return row.negative && value !== 0 ? -value : value
}

function rankedRows(rows: ScoreRow[]): ScoreRow[] {
  const sorted = [...rows].sort((a, b) => {
    const scoreDifference = (scoreOf(b) || 0) - (scoreOf(a) || 0)
    return scoreDifference || SEAT_PRIORITY[a.seat] - SEAT_PRIORITY[b.seat]
  })
  const ranks = new Map(sorted.map((row, index) => [row.player_id, index + 1]))
  return rows.map((row) => ({
    ...row,
    previewRank: ranks.get(row.player_id) || 0,
    displayScore: formatScore(scoreOf(row) || 0),
  }))
}

let pollTimer: number | undefined

Page({
  data: {
    loading: true,
    submitting: false,
    matchId: "",
    currentPlayerId: "",
    match: null as MatchResponse | null,
    scoreRows: [] as ScoreRow[],
    currentTotal: 0,
    currentTotalDisplay: "0",
    validTotalDisplay: "100,000",
    canSubmit: false,
    showConfirmation: false,
    scoresConfirmed: false,
    endedHandled: false,
  },

  async onLoad(options: Record<string, string | undefined>) {
    this.setData({ matchId: options.matchId || "" })
    await this.loadMatch(true)
  },

  onShow() {
    if (this.data.matchId && !this.data.loading) {
      void this.loadMatch(false)
    }
    this.startPolling()
  },

  onHide() {
    this.stopPolling()
  },

  onUnload() {
    this.stopPolling()
  },

  startPolling() {
    if (pollTimer !== undefined) return
    pollTimer = setInterval(() => void this.loadMatch(false), 5000)
  },

  stopPolling() {
    if (pollTimer === undefined) return
    clearInterval(pollTimer)
    pollTimer = undefined
  },

  async loadMatch(initial: boolean) {
    try {
      const [me, match] = await Promise.all([
        getMe(),
        this.data.matchId ? getMatch(this.data.matchId) : getCurrentMatch(),
      ])
      if (!match) {
        wx.switchTab({ url: "/pages/home/index" })
        return
      }
      const matchChanged = this.data.match?.id !== match.id
      const participants = [...match.participants].sort(
        (a, b) => SEAT_PRIORITY[a.seat] - SEAT_PRIORITY[b.seat],
      )
      this.setData({
        match,
        matchId: match.id,
        currentPlayerId: me.player_id,
        loading: false,
        ...(initial || matchChanged
          ? {
            scoreRows: participants.map((participant) => ({
              ...participant,
              digits: "",
              negative: false,
              displayScore: "0",
              previewRank: 0,
            })),
          }
          : {}),
      })
      if (match.status !== "IN_PROGRESS" && !this.data.endedHandled) {
        this.handleEndedMatch(match)
      }
    } catch (error) {
      if (initial) {
        wx.showModal({
          title: "无法读取对局",
          content: error instanceof Error ? error.message : "请稍后重试。",
          showCancel: false,
          success: () => wx.navigateBack(),
        })
      }
    }
  },

  handleEndedMatch(match: MatchResponse) {
    this.stopPolling()
    this.setData({ endedHandled: true })
    wx.showModal({
      title: match.status === "COMPLETED" ? "该对局分数已被提交" : "对局已取消",
      content: match.status === "COMPLETED" ? "本场对局已经完成结算。" : "本场对局已由工作人员取消。",
      showCancel: false,
      confirmText: "好的",
      success: () => wx.switchTab({ url: "/pages/home/index" }),
    })
  },

  handleScoreInput(event: InputEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    const digits = event.detail.value.replace(/\D/g, "").replace(/^0+(?=\d)/, "")
    this.setData({
      scoreRows: this.data.scoreRows.map((row) =>
        row.player_id === playerId ? { ...row, digits } : row,
      ),
    })
    this.updateTotal()
  },

  handleToggleSign(event: WechatMiniprogram.BaseEvent) {
    const playerId = String(event.currentTarget.dataset.playerId || "")
    this.setData({
      scoreRows: this.data.scoreRows.map((row) =>
        row.player_id === playerId ? { ...row, negative: !row.negative } : row,
      ),
    })
    this.updateTotal()
  },

  updateTotal() {
    const scores = this.data.scoreRows.map(scoreOf)
    const allEntered = scores.every((score) => score !== null)
    const total = scores.reduce<number>((sum, score) => sum + (score || 0), 0)
    this.setData({
      currentTotal: total,
      currentTotalDisplay: formatScore(total),
      canSubmit: allEntered && total === 100000,
    })
  },

  handleOpenConfirmation() {
    if (!this.data.canSubmit || this.data.submitting) return
    this.setData({
      scoreRows: rankedRows(this.data.scoreRows),
      showConfirmation: true,
      scoresConfirmed: false,
    })
  },

  handleCloseConfirmation() {
    if (this.data.submitting) return
    this.setData({ showConfirmation: false, scoresConfirmed: false })
  },

  handleConfirmationChange(event: CheckboxEvent) {
    this.setData({ scoresConfirmed: event.detail.value.includes("confirmed") })
  },

  preventTouchMove() {},

  async handleConfirmSubmit() {
    if (!this.data.scoresConfirmed || this.data.submitting) return
    const scores = this.data.scoreRows.reduce<Record<string, number>>(
      (result, row) => {
        result[row.player_id] = scoreOf(row) || 0
        return result
      },
      {},
    )
    this.setData({ submitting: true })
    try {
      await submitScores(this.data.matchId, scores)
      this.finishWithMessage("分数已成功提交", "本场对局已经完成结算。")
    } catch (error) {
      if (error instanceof ApiRequestError && error.code === "network_error") {
        try {
          const match = await getMatch(this.data.matchId)
          if (match.status === "COMPLETED") {
            const ownSubmission = match.score_submitted_by === this.data.currentPlayerId
            this.finishWithMessage(
              ownSubmission ? "分数已成功提交" : "该对局分数已被提交",
              "本场对局已经完成结算。",
            )
            return
          }
        } catch {
          // Preserve the original network error if reconciliation also fails.
        }
      }
      if (
        error instanceof ApiRequestError
        && error.code === "match_already_completed"
      ) {
        this.finishWithMessage("该对局分数已被提交", "本场对局已经完成结算。")
        return
      }
      wx.showModal({
        title: "提交失败",
        content: error instanceof Error ? error.message : "请稍后重试。",
        showCancel: false,
      })
    } finally {
      this.setData({ submitting: false })
    }
  },

  finishWithMessage(title: string, content: string) {
    this.stopPolling()
    this.setData({ showConfirmation: false, endedHandled: true })
    wx.showModal({
      title,
      content,
      showCancel: false,
      confirmText: "好的",
      success: () => wx.switchTab({ url: "/pages/home/index" }),
    })
  },
})
