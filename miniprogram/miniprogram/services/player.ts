import type { MeResponse, UseDefaultRatingRequest } from "../types/api"
import { request } from "../utils/request"

export function getMe(): Promise<MeResponse> {
  return request<MeResponse>("/me/")
}

export function useDefaultRating(
  profile: UseDefaultRatingRequest,
): Promise<MeResponse> {
  return request<MeResponse>("/me/use-default-rating/", {
    method: "POST",
    data: profile,
  })
}
