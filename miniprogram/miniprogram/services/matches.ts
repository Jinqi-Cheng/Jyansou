import type {
  MatchCreateRequest,
  MatchResponse,
  PlayerSummary,
} from "../types/api"
import { request } from "../utils/request"

export function searchPlayers(keyword: string): Promise<PlayerSummary[]> {
  return request<PlayerSummary[]>(`/players/?keyword=${encodeURIComponent(keyword)}`)
}

export function createMatch(payload: MatchCreateRequest): Promise<MatchResponse> {
  return request<MatchResponse>("/matches/", {
    method: "POST",
    data: payload,
  })
}

export function getCurrentMatch(): Promise<MatchResponse | null> {
  return request<MatchResponse | null>("/matches/current/")
}

export function getMatch(matchId: string): Promise<MatchResponse> {
  return request<MatchResponse>(`/matches/${matchId}/`)
}

export function submitScores(
  matchId: string,
  scores: Record<string, number>,
): Promise<MatchResponse> {
  return request<MatchResponse>(`/matches/${matchId}/scores/`, {
    method: "POST",
    data: { scores },
  })
}
