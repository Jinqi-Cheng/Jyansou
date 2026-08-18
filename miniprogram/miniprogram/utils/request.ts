import { ACCESS_TOKEN_STORAGE_KEY, API_BASE_URL } from "../config"
import type { ApiErrorResponse } from "../types/api"

type HttpMethod = "GET" | "POST" | "PUT" | "DELETE"

interface RequestOptions {
  method?: HttpMethod
  data?: WechatMiniprogram.IAnyObject
  authenticated?: boolean
}

export class ApiRequestError extends Error {
  constructor(
    message: string,
    public readonly statusCode: number,
    public readonly code = "request_failed",
  ) {
    super(message)
    this.name = "ApiRequestError"
  }
}

export function getAccessToken(): string {
  return (wx.getStorageSync(ACCESS_TOKEN_STORAGE_KEY) as string) || ""
}

export function setAccessToken(token: string): void {
  wx.setStorageSync(ACCESS_TOKEN_STORAGE_KEY, token)
}

export function clearAccessToken(): void {
  wx.removeStorageSync(ACCESS_TOKEN_STORAGE_KEY)
}

export function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const authenticated = options.authenticated !== false
  const token = getAccessToken()

  if (authenticated && !token) {
    return Promise.reject(
      new ApiRequestError("尚未设置本地测试令牌。", 401, "missing_token"),
    )
  }

  return new Promise<T>((resolve, reject) => {
    wx.request({
      url: `${API_BASE_URL}${path}`,
      method: options.method || "GET",
      data: options.data,
      header: {
        Accept: "application/json",
        ...(authenticated ? { Authorization: `Bearer ${token}` } : {}),
      },
      success(response) {
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve(response.data as unknown as T)
          return
        }

        if (response.statusCode === 401) {
          clearAccessToken()
        }
        const payload = response.data as unknown as ApiErrorResponse
        reject(
          new ApiRequestError(
            payload.error?.message || `请求失败（${response.statusCode}）`,
            response.statusCode,
            payload.error?.code,
          ),
        )
      },
      fail(error) {
        reject(
          new ApiRequestError(
            error.errMsg.includes("fail")
              ? "无法连接本地后端，请确认 Django 已启动。"
              : error.errMsg,
            0,
            "network_error",
          ),
        )
      },
    })
  })
}
