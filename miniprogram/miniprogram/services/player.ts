import type { MeResponse } from "../types/api"
import { request } from "../utils/request"

export function getMe(): Promise<MeResponse> {
  return request<MeResponse>("/me/")
}
