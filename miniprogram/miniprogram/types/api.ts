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
