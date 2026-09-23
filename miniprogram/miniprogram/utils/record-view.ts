import type { RecentPlacement, RecordSummary } from "../types/api"

export interface RecordSummaryView {
  playerId: string
  venueName: string
  venueRank: string
  totalMatches: string
  currentR: string
  rankAndPt: string
  firstRate: string
  secondRate: string
  thirdRate: string
  fourthRate: string
  highestScore: string
  averageRank: string
  averageScore: string
  hasVenue: boolean
}

function formatDecimal(value: number | string | null, digits = 2): string {
  if (value === null || value === "") return "—"
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : "—"
}

function formatInteger(value: number | null): string {
  return value === null ? "—" : value.toLocaleString("zh-CN")
}

function formatRate(value: number): string {
  return `${(Number(value) * 100).toFixed(2)}%`
}

export function buildRecordSummaryView(summary: RecordSummary): RecordSummaryView {
  const rating = summary.rating
  const pt =
    rating.current_pt === null
      ? ""
      : rating.promotion_required_pt === null
        ? `${rating.current_pt} PT`
        : `${rating.current_pt}/${rating.promotion_required_pt} PT`
  return {
    playerId: summary.player_id,
    venueName: summary.venue?.name || "暂未选择",
    venueRank: summary.venue_rank === null ? "—" : `第 ${summary.venue_rank} 名`,
    totalMatches: summary.statistics.total_matches.toLocaleString("zh-CN"),
    currentR: formatDecimal(summary.rating.current_r),
    rankAndPt: `${rating.current_rank || "未定级"}${pt ? ` · ${pt}` : ""}`,
    firstRate: formatRate(summary.statistics.first_rate),
    secondRate: formatRate(summary.statistics.second_rate),
    thirdRate: formatRate(summary.statistics.third_rate),
    fourthRate: formatRate(summary.statistics.fourth_rate),
    highestScore: formatInteger(summary.statistics.highest_score),
    averageRank:
      summary.average_rank === null ? "—" : `${formatDecimal(summary.average_rank)} 位`,
    averageScore: formatDecimal(summary.statistics.average_score),
    hasVenue: Boolean(summary.venue),
  }
}

export function drawRankChart(placements: RecentPlacement[]): void {
  if (!placements.length) return
  wx.createSelectorQuery()
    .select("#rankChart")
    .boundingClientRect((result) => {
      const rect = result as { width: number; height: number } | null
      if (!rect?.width || !rect.height) return
      const context = wx.createCanvasContext("rankChart")
      const padding = { left: 36, right: 14, top: 14, bottom: 20 }
      const chartWidth = rect.width - padding.left - padding.right
      const chartHeight = rect.height - padding.top - padding.bottom

      context.clearRect(0, 0, rect.width, rect.height)
      context.setFontSize(11)
      context.setTextAlign("center")
      context.setTextBaseline("middle")
      for (let rank = 1; rank <= 4; rank += 1) {
        const y = padding.top + ((rank - 1) / 3) * chartHeight
        context.setStrokeStyle("rgba(112, 103, 121, 0.18)")
        context.setLineWidth(1)
        context.beginPath()
        context.moveTo(padding.left, y)
        context.lineTo(rect.width - padding.right, y)
        context.stroke()
        context.setFillStyle("#706779")
        context.fillText(`${rank}位`, 16, y)
      }

      const points = placements.map((placement, index) => ({
        x:
          placements.length === 1
            ? padding.left + chartWidth / 2
            : padding.left + (index / (placements.length - 1)) * chartWidth,
        y: padding.top + ((placement.rank - 1) / 3) * chartHeight,
        placement: placement.rank,
      }))
      context.setStrokeStyle("#2864dc")
      context.setLineWidth(3)
      context.setLineJoin("round")
      context.beginPath()
      points.forEach((point, index) => {
        if (index === 0) context.moveTo(point.x, point.y)
        else context.lineTo(point.x, point.y)
      })
      context.stroke()
      points.forEach((point) => {
        const placementColors = ["#b5df25", "#3e79ea", "#ff7a59", "#8a7c9b"]
        context.setFillStyle(placementColors[point.placement - 1] || "#2864dc")
        context.setStrokeStyle("#ffffff")
        context.setLineWidth(2)
        context.beginPath()
        context.arc(point.x, point.y, 4, 0, Math.PI * 2)
        context.fill()
        context.stroke()
      })
      context.draw()
    })
    .exec()
}
