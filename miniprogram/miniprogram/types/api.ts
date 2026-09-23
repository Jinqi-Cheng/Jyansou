export interface Venue {
  id: number
  name: string
  code: string
}

export type AttendanceStatus = "CHECKED_IN" | "CHECKED_OUT"

export interface VenueVisit {
  id: number
  venue: Venue
  status: AttendanceStatus
  checked_in_at: string
  checked_in_at_display: string
  checked_out_at: string | null
  checked_out_at_display: string | null
  duration_minutes: number | null
  duration_display: string | null
}

export interface AttendanceResponse {
  status: AttendanceStatus
  visit: VenueVisit | null
}

export interface RatingProfile {
  rating_system: string
  current_rank: string
  current_pt: number | null
  current_r: number | null
  initialized: boolean
}

export interface RecordRatingProfile extends RatingProfile {
  promotion_required_pt: number | null
}

export interface PlayerStatistics {
  total_matches: number
  highest_score: number | null
  average_score: number | null
  first_count: number
  second_count: number
  third_count: number
  fourth_count: number
  first_rate: number
  second_rate: number
  third_rate: number
  fourth_rate: number
}

export interface MeResponse {
  player_id: string
  phone: string | null
  status: "ACTIVE" | "PENDING_LEGACY_RATING" | "DISABLED"
  initialization_source: "UNSET" | "NEW_PLAYER_DEFAULT" | "STAFF_LEGACY_ENTRY"
  current_venue: Venue | null
  attendance_status: AttendanceStatus
  rating: RatingProfile
  statistics: PlayerStatistics
}

export interface ApiErrorResponse {
  error?: {
    code?: string
    message?: string
    details?: unknown
  }
}

export interface RegisteredWeChatLoginResponse {
  registered: true
  access_token: string
  player: MeResponse
}

export interface UnregisteredWeChatLoginResponse {
  registered: false
  registration_token: string
  registration_expires_in: number
}

export type WeChatLoginResponse =
  | RegisteredWeChatLoginResponse
  | UnregisteredWeChatLoginResponse

export interface WeChatRegistrationRequest {
  registration_token: string
  player_id?: string
  phone: string
  venue_id: number
  is_legacy_player: boolean
}

export interface UseDefaultRatingRequest {
  player_id: string
  phone: string
}

export type MatchSeat = "EAST" | "SOUTH" | "WEST" | "NORTH"
export type MatchStatus = "IN_PROGRESS" | "COMPLETED" | "CANCELLED"

export interface PlayerSummary {
  player_id: string
  status: MeResponse["status"]
}

export interface MatchParticipant {
  player_id: string
  seat: MatchSeat
  seat_name: string
  final_score: number | null
  rank: number | null
  pt_delta: number | null
  r_delta: number | null
}

export interface MatchResponse {
  id: string
  venue: Venue
  status: MatchStatus
  created_by: string
  automatic_seating: boolean
  ruleset_code: string
  ruleset_version: string
  started_at: string
  completed_at: string | null
  is_valid: boolean | null
  score_submitted_by: string | null
  score_submitted_at: string | null
  participants: MatchParticipant[]
  rating_calculation_status: "NOT_APPLICABLE" | "PENDING_RULESET" | "COMPLETED" | "INVALIDATED"
}

export interface MatchCreateRequest {
  players: string[]
  automatic_seating: boolean
  seats?: Record<string, MatchSeat>
}

export interface RecentPlacement {
  match_id: string
  started_at: string
  rank: number
}

export interface RecordSummary {
  player_id: string
  venue: Venue | null
  venue_rank: number | null
  rating: RecordRatingProfile
  statistics: PlayerStatistics
  average_rank: number | null
  recent_placements: RecentPlacement[]
}

export interface VenueRankingPlayer {
  venue_rank: number
  player_id: string
  current_rank: string
  current_pt: number | null
  current_r: number | string
  is_current_player: boolean
}

export interface VenueRankingResponse {
  venue: Pick<Venue, "id" | "name">
  players: VenueRankingPlayer[]
}

export interface FortuneRankingPlayer {
  player_id: string
  fortune_value: number
  encounters: number
  win_rate: number
  opponent_average_rank: number
  own_average_rank: number
}

export interface FortuneRankingResponse {
  players: FortuneRankingPlayer[]
}

export interface MatchRecord {
  id: string
  venue: Venue
  started_at: string
  completed_at: string
  participants: MatchParticipant[]
}

export interface PaginatedResponse<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
