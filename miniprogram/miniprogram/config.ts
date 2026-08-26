type MiniProgramEnvVersion = "develop" | "trial" | "release"

const API_BASE_URLS: Record<MiniProgramEnvVersion, string> = {
  develop: "http://127.0.0.1:8000/api/v1",
  trial: "https://api.gumiao.com.cn/api/v1",
  release: "https://api.gumiao.com.cn/api/v1",
}

function getEnvVersion(): MiniProgramEnvVersion {
  try {
    const envVersion = wx.getAccountInfoSync().miniProgram.envVersion
    if (envVersion === "trial" || envVersion === "release") {
      return envVersion
    }
  } catch (_error) {
    // Unit-like tooling outside WeChat Developer Tools uses local development.
  }
  return "develop"
}

export const MINIPROGRAM_ENV_VERSION = getEnvVersion()
export const API_BASE_URL = API_BASE_URLS[MINIPROGRAM_ENV_VERSION]

export const ACCESS_TOKEN_STORAGE_KEY = "gumiaomahjong_access_token"
