import type {
  MatchRecord,
  PaginatedResponse,
  RecordSummary,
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
