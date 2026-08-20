import type { Venue } from "../types/api"
import { request } from "../utils/request"

export function listVenues(): Promise<Venue[]> {
  return request<Venue[]>("/venues/", { authenticated: false })
}
