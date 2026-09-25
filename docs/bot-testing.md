# 微信群 Bot 测试指南

## 1. 架构

业务事务将完整消息快照写入 `BroadcastMessage` Outbox。Windows Bot 主动请求服务器领取一条消息，调用本机微信发送，成功后先记录本地消息 ID，再向服务器提交回执。

微信发送失败不会回滚入场、出场、开局或结算。失败消息按指数退避重新进入队列；租约过期后可以重新领取。本地 SQLite 用于避免“微信已发送但服务器回执丢失”时重复发送。

## 2. 本地后端测试

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\python.exe manage.py test broadcasts
.\.venv\Scripts\python.exe manage.py test
```

在总后台或雀庄后台编辑雀庄：

1. 填写唯一的微信群名称；
2. 如已解析到稳定的 chatroom ID，可填写微信群内部 ID；
3. 勾选“启用微信群播报”；
4. 之后产生的新事件才会写入播报队列，不补发启用前的历史事件。

## 3. Windows Agent 测试

Bot 必须在保持微信登录的交互桌面运行。SSH 只用于部署和查看日志，不能直接承载微信界面自动化进程。

```powershell
cd <Bot 工作目录>\app
Copy-Item config.example.env .env
# 在本机编辑 .env，填入 API 地址和 Bot Token；不得复制到聊天或提交。
# 保持 JYANSOU_BOT_VERIFY_SEND=false 可跳过微信数据库核验，减少 GUI 延迟。
..\.venv\Scripts\python.exe agent.py --once
```

Agent 在同一进程内复用微信 GUI 客户端和当前群会话。开启 `JYANSOU_BOT_VERIFY_SEND` 会在每次发送前后读取微信数据库，仅用于需要强校验的排障场景。
启动脚本使用 WeChatAuto 的 `fast` 节奏档，避免 `calm` 档在连续三条消息后触发 60 至 150 秒冷却。

单次测试通过后运行 `install-task.ps1`。计划任务必须使用：

- 当前已登录的 Bot Windows 用户；
- `Interactive` 登录类型；
- 仅在用户已登录时运行；
- 登录时触发。

## 4. 业务验收

- 入场：显示玩家 ID 和“来了”。
- 出场：显示玩家 ID、本次出场时间减去本次入场时间得到的到店时长，以及本次入场至出场期间完成的有效对局累计 R/PT 变化；展示名称仍为“今日到店时长”，但不按自然日切分，也不合并同日其他入场区间；正数带 `+`，负数带 `-`，零不带符号。
- 开局：按东南西北显示玩家 ID、当前段位和最近 5 场顺位；“近期顺位”另起一行，顺位从较早到最近，不足 5 场显示已有记录，各玩家之间空一行。
- 结算：按一至四位显示玩家 ID、最终点数、该局 PT 变化，并显示对局时长，各玩家之间空一行。
- 升段：显示结算时间和新段位；只播报升段，多人升段合并；重复升回同一段位仍播报。
- 停止或锁定 Bot Windows 后，业务操作仍成功，消息保留待重试。
- 恢复 Bot 后，待发送消息按创建顺序送达，后台状态变为“已发送”。

## 5. 安全要求

- 不使用 RDP，不关闭 Tailscale SSH 防火墙限制。
- 不提交 Bot `.env`、本地 SQLite、日志或任何密钥。
- 不通过命令输出服务器或 Bot Token。
- 不使用 Bot 进行营销群发或陌生用户触达。
