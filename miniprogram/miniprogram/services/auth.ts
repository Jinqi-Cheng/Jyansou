import type {
  RegisteredWeChatLoginResponse,
  WeChatLoginResponse,
  WeChatRegistrationRequest,
} from "../types/api"
import { request } from "../utils/request"

function getWeChatLoginCode(): Promise<string> {
  return new Promise((resolve, reject) => {
    wx.login({
      success(result) {
        if (result.code) {
          resolve(result.code)
          return
        }
        reject(new Error("微信没有返回登录凭证，请重新尝试。"))
      },
      fail() {
        reject(new Error("无法唤起微信登录，请重新尝试。"))
      },
    })
  })
}

export async function loginWithWeChat(): Promise<WeChatLoginResponse> {
  const code = await getWeChatLoginCode()
  return request<WeChatLoginResponse>("/auth/wechat/login/", {
    method: "POST",
    data: { code },
    authenticated: false,
  })
}

export function registerWithWeChat(
  registration: WeChatRegistrationRequest,
): Promise<RegisteredWeChatLoginResponse> {
  return request<RegisteredWeChatLoginResponse>("/auth/wechat/register/", {
    method: "POST",
    data: registration,
    authenticated: false,
  })
}
