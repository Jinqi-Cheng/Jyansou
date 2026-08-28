let loginPromptOpen = false

export function showLoginPrompt() {
  if (loginPromptOpen) return

  loginPromptOpen = true
  wx.showModal({
    title: "登录后使用此功能",
    content:
      "开桌、录分和战绩需要关联具体玩家。未登录时不会创建或保存任何对局数据。",
    cancelText: "暂不登录",
    confirmText: "去登录",
    success(result) {
      if (result.confirm) {
        wx.switchTab({ url: "/pages/profile/index" })
      }
    },
    complete() {
      loginPromptOpen = false
    },
  })
}
