# Jyansou Windows WeChat Bot

该程序运行在保持微信登录的专用 Windows 电脑上。它主动轮询 Jyansou 后端的播报 Outbox，调用本机微信发送消息，然后提交成功或失败回执。

## 运行约束

- 必须使用已登录用户的交互桌面运行，不能作为 Session 0 Windows 服务运行。
- Windows 不能休眠或自动锁屏，微信必须保持登录。
- 不使用 RDP；远程维护使用 Tailscale + SSH。
- 每个消息 ID 发送成功后先写入本地 SQLite，再向服务器回执，以减少网络中断造成的重复发送。

## 配置

1. 将本目录部署到 Bot 工作目录的 `app` 子目录，虚拟环境放在相邻的 `.venv`。
2. 复制 `config.example.env` 为 `.env`。
3. 设置与服务器相同的 `JYANSOU_BOT_API_TOKEN`，不得提交 `.env`。
4. `JYANSOU_BOT_VERIFY_SEND=false` 使用 UI 操作结果作为成功依据，不读取微信数据库，延迟较低；设置为 `true` 会额外核对微信数据库，但可能产生一分钟以上延迟。
5. 安装 `requirements.txt` 后运行 `python agent.py --once` 做单次轮询测试。
6. 验证通过后，以当前用户运行 `install-task.ps1` 创建登录启动任务。

Agent 会在进程内复用同一个微信 GUI 客户端和当前群会话，避免每条消息重复初始化微信窗口。窗口句柄失效或发送失败后会自动重建客户端。

启动脚本使用 WeChatAuto 官方提供的 `fast` 节奏档。该档仍保留必要的点击和输入等待，但允许短时间连续处理最多 20 条消息；不要改成 `off`，以免界面尚未响应就执行下一步。

日志位于 `logs\agent.log`，本地发送幂等记录位于 `state\delivery.sqlite3`。

HTTPS 使用 requirements.txt 锁定的 certifi 根证书包，保留证书链与域名校验，避免 Windows CA 存储中的交叉签名证书影响 Python/OpenSSL。更新依赖时同步维护 certifi，禁止关闭 TLS 校验。
