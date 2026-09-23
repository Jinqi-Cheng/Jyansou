import type {
  FortuneRankingResponse,
  MatchRecord,
  PaginatedResponse,
  RecordSummary,
  VenueRankingResponse,
} from "../types/api"
import { request } from "../utils/request"

export function getRecordSummary(playerId?: string): Promise<RecordSummary> {
  const path = playerId
    ? `/records/players/${encodeURIComponent(playerId)}/`
    : "/records/summary/"
  return request<RecordSummary>(path)
}

export function getHistoricalRecords(
  page = 1,
): Promise<PaginatedResponse<MatchRecord>> {
  return request<PaginatedResponse<MatchRecord>>(`/records/?page=${page}`)
}

export function getVenueRanking(playerId?: string): Promise<VenueRankingResponse> {
  const query = playerId ? `?player_id=${encodeURIComponent(playerId)}` : ""
  return request<VenueRankingResponse>(`/rankings/venue/${query}`)
}

export function getFortuneRanking(): Promise<FortuneRankingResponse> {
  return request<FortuneRankingResponse>("/rankings/fortune/")
}
