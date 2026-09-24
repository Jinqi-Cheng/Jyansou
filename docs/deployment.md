# 谷喵生产环境部署指南

> 最后更新：2026-09-09

本文是 `gumiao.com.cn` 首次上线和后续更新的操作手册。任何密码、私钥、微信 AppSecret、Django Secret Key 或数据库凭据都不得写入本文、聊天记录或 Git。

## 1. 已确认的资源和架构

- 阿里云 ECS：2 vCPU / 2 GiB / 3 Mbps
- 操作系统：Ubuntu 24.04 LTS 64 位（x86_64）
- 公网 IPv4：`8.156.67.151`
- 主域名：`gumiao.com.cn`
- 应用目录：`/srv/jyansou`
- 应用用户：`jyansou`
- 数据库：本机 PostgreSQL
- 应用服务：Gunicorn，仅监听 `127.0.0.1:8000`
- 公网入口：Nginx，仅开放 HTTP/HTTPS

| 域名 | 用途 | Django 路径 |
| --- | --- | --- |
| `api.gumiao.com.cn` | 小程序 API | `/api/v1/` |
| `admin.gumiao.com.cn` | 平台总后台 | `/admin/` |
| `venue.gumiao.com.cn` | 雀庄后台 | `/venue/` |

三个入口复用一个 Django、Gunicorn 和 PostgreSQL，由 Nginx 按域名隔离可访问路径。`gumiao.com.cn` 与 `www.gumiao.com.cn` 暂不部署网页。

## 2. 首次部署前准备

必须先完成：

- 域名 ICP 备案可用；
- 三个子域名均解析到 `8.156.67.151`；
- 阿里云安全组仅向公网开放 `80`、`443`，SSH `22` 仅允许可信 IP；
- 在微信公众平台准备正式 AppID、重新生成且未泄露的 AppSecret；
- 准备两个不同的随机密码：PostgreSQL 密码和 Django Secret Key；
- 决定首位平台超级管理员的用户名和强密码。

随机生成 Django Secret Key 可在自己的电脑执行：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

不要把输出粘贴到聊天或提交到仓库，只在服务器环境文件中填写。

## 3. 安装系统软件

SSH 登录服务器后执行：

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y git nginx postgresql postgresql-contrib python3 python3-venv python3-pip certbot python3-certbot-nginx
```

创建不可直接登录的应用用户和目录：

```bash
sudo adduser --system --group --home /srv/jyansou jyansou
sudo install -d -o jyansou -g jyansou /srv/jyansou
sudo install -d -o root -g jyansou -m 0750 /etc/jyansou
```

## 4. 拉取代码并安装 Python 依赖

```bash
sudo -u jyansou git clone https://github.com/Jinqi-Cheng/Jyansou.git /srv/jyansou
sudo -u jyansou python3 -m venv /srv/jyansou/backend/.venv
sudo -u jyansou /srv/jyansou/backend/.venv/bin/pip install --upgrade pip
sudo -u jyansou /srv/jyansou/backend/.venv/bin/pip install -r /srv/jyansou/backend/requirements-prod.txt
```

`requirements-prod.txt` 在基础依赖上增加 PostgreSQL 驱动和 Gunicorn。本地 Windows 开发仍使用 `requirements.txt` 和 SQLite。

## 5. 创建 PostgreSQL 数据库

先生成一个只在服务器保存的强数据库密码，再进入 PostgreSQL：

```bash
sudo -u postgres psql
```

在 `psql` 中执行，必须把示例密码替换掉：

```sql
CREATE USER jyansou WITH PASSWORD '替换为数据库强密码';
CREATE DATABASE jyansou OWNER jyansou ENCODING 'UTF8';
\q
```

生产环境从空 PostgreSQL 数据库开始，测试 SQLite 数据不迁移上线。若未来需要迁移真实数据，必须单独制定、演练并备份后再做。

## 6. 配置生产环境变量

复制仓库模板：

```bash
sudo cp /srv/jyansou/deploy/env/production.env.example /etc/jyansou/jyansou.env
sudo chown root:jyansou /etc/jyansou/jyansou.env
sudo chmod 0640 /etc/jyansou/jyansou.env
sudo nano /etc/jyansou/jyansou.env
```

逐项替换 `DJANGO_SECRET_KEY`、`POSTGRES_PASSWORD`、`WECHAT_MINIPROGRAM_APP_ID`、`WECHAT_MINIPROGRAM_APP_SECRET`、`WECHAT_BOT_API_TOKEN`。不得保留任何 `replace-with-...` 示例值。Django、数据库和 Bot 随机密钥建议都用上面的 `secrets.token_urlsafe(64)` 生成，避免环境文件中出现空格或 Shell 特殊字符。`WECHAT_BOT_API_TOKEN` 必须在服务器和 Bot Windows 的本地 `.env` 中保持一致，但不得复制到聊天或提交到 Git。

初次申请 HTTPS 前，保持 `DJANGO_SECURE_SSL_REDIRECT=false` 和 `DJANGO_SECURE_HSTS_SECONDS=0`，避免证书尚未签发时应用先强制跳转。证书签发成功后必须立即开启 HTTPS 跳转；HTTPS 稳定后再逐步开启 HSTS。

## 7. 上线前执行 Django 检查

后续命令用 systemd 的环境文件加载生产配置：

```bash
cd /srv/jyansou/backend
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py check'
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py migrate'
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py collectstatic --noinput'
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py createsuperuser'
```

生产配置缺少密钥、域名或数据库凭据时，Django 会直接拒绝启动；生产环境也不允许回退到 SQLite。

## 8. 安装并启动 Gunicorn

```bash
sudo cp /srv/jyansou/deploy/systemd/jyansou.service /etc/systemd/system/jyansou.service
sudo systemctl daemon-reload
sudo systemctl enable --now jyansou
sudo systemctl status jyansou --no-pager
curl http://127.0.0.1:8000/api/v1/health/
```

最后一条应返回 `status: ok`。如果失败，执行 `sudo journalctl -u jyansou -n 100 --no-pager` 查看日志。

## 9. 安装 Nginx 配置

```bash
sudo cp /srv/jyansou/deploy/nginx/jyansou.conf /etc/nginx/sites-available/jyansou.conf
sudo ln -s /etc/nginx/sites-available/jyansou.conf /etc/nginx/sites-enabled/jyansou.conf
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

先验证 HTTP 路由：

```bash
curl http://api.gumiao.com.cn/api/v1/health/
curl -I http://admin.gumiao.com.cn/
curl -I http://venue.gumiao.com.cn/
```

API 应健康，两个后台根路径应分别跳转到 `/admin/` 和 `/venue/`；错误域名或错误入口应返回 404。

## 10. 申请 HTTPS 证书

```bash
sudo certbot --nginx -d api.gumiao.com.cn -d admin.gumiao.com.cn -d venue.gumiao.com.cn
sudo nginx -t
sudo systemctl reload nginx
sudo certbot renew --dry-run
```

在 Certbot 询问时选择将 HTTP 重定向到 HTTPS。然后验证：

编辑 `/etc/jyansou/jyansou.env`，将 `DJANGO_SECURE_SSL_REDIRECT` 改为 `true`，再重启应用：

```bash
sudo systemctl restart jyansou
cd /srv/jyansou/backend
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py check --deploy'
```

`check --deploy` 在 HSTS 仍为 `0` 时会保留一条预期的 HSTS 提醒；其余安全提醒应处理完毕。然后验证：

```bash
curl https://api.gumiao.com.cn/api/v1/health/
curl -I https://admin.gumiao.com.cn/admin/
curl -I https://venue.gumiao.com.cn/venue/
```

连续稳定运行并确认所有需要的子域名都有 HTTPS 后，可先将 HSTS 改为 `3600` 观察，再逐步提升到 `31536000`。只有所有子域名都永久支持 HTTPS 时才能启用 `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=true`；暂不启用 preload。

## 11. 配置微信小程序并内部测试

在微信公众平台把 request 合法域名配置为 `https://api.gumiao.com.cn`。

小程序会根据微信版本自动选择接口：

| 小程序环境 | API 地址 |
| --- | --- |
| 开发版 `develop` | `http://127.0.0.1:8000/api/v1` |
| 体验版 `trial` | `https://api.gumiao.com.cn/api/v1` |
| 正式版 `release` | `https://api.gumiao.com.cn/api/v1` |

因此开发者工具仍可联调本机，上传后的体验版和正式版不会误连 localhost。上传体验版前，应在开发者工具中重新启用合法域名、TLS 和 HTTPS 校验，再完成真机内部测试。

## 12. 通过 Workbench CLI 连接生产服务器

Workbench CLI 安装在本地 Windows 电脑，不安装在 ECS 内。它通过已经配置的阿里云 RAM 凭据连接实例，因此自动部署不需要等待 SSH 私钥密码，也不需要先执行 `ssh jyansou-ecs`。

当前生产实例参数：

| 参数 | 值 |
| --- | --- |
| Workbench CLI | `C:\Program Files\workbench\workbench.exe` |
| Region | `cn-chengdu` |
| Instance ID | `i-2vc4gganv4h6dhkf93cy` |
| 默认远程用户 | `root` |

### 12.1 新会话的首选连通性检查

新会话需要访问生产服务器时，应直接在本地 PowerShell 执行以下命令，不要先尝试 SSH：

```powershell
& 'C:\Program Files\workbench\workbench.exe' exec `
  --instance-id i-2vc4gganv4h6dhkf93cy `
  --region cn-chengdu `
  --user-name root `
  --timeout 30 `
  --command "whoami; hostname; date --iso-8601=seconds"
```

正常结果应依次包含 `root`、服务器主机名和当前时间。此命令成功后，后续自动检查和部署都继续使用 Workbench `exec`，无需再检查 SSH 密钥。

### 12.2 执行非交互远程命令

单次检查使用：

```powershell
& 'C:\Program Files\workbench\workbench.exe' exec `
  --instance-id i-2vc4gganv4h6dhkf93cy `
  --region cn-chengdu `
  --user-name root `
  --timeout 60 `
  --command "systemctl is-active jyansou; df -h /; free -h"
```

需要程序读取结果时增加 `--output json`。每次 `exec` 都在独立 Shell 中运行，前一次命令的 `cd` 和环境变量不会保留；有上下文依赖的命令必须放在同一个 `--command` 中，并以 `set -e` 或 `set -eu` 开头，让其中任一步失败时返回非零状态。

不要通过命令读取或输出 `/etc/jyansou/jyansou.env`，也不要将密码、私钥、AccessKey 或微信 AppSecret 放进 `--command`、聊天记录或仓库。

### 12.3 打开交互式服务器终端

只有确实需要人工逐条操作时才使用：

```powershell
& 'C:\Program Files\workbench\workbench.exe' connect `
  --instance-id i-2vc4gganv4h6dhkf93cy `
  --region cn-chengdu `
  --user-name root
```

在交互终端中：

- 输入 `/exit` 或按 `Ctrl+D`：退出并关闭会话；
- 输入 `/detach`：暂时离开但保留服务器会话，下次 `connect` 会自动恢复；
- 增加 `--new`：强制创建一个新会话，不恢复旧会话。

### 12.4 Workbench 连接失败时

先执行：

```powershell
& 'C:\Program Files\workbench\workbench.exe' version
& 'C:\Program Files\workbench\workbench.exe' config list
& 'C:\Program Files\workbench\workbench.exe' list ecs --region cn-chengdu --status Running
```

判断顺序：

1. 找不到可执行文件：确认 Workbench CLI 是否仍安装在上述路径；
2. 找不到配置或凭据过期：运行 `workbench config`，在本机交互式重新配置 RAM 凭据；凭据不得发到聊天中；
3. 实例列表中没有目标实例：检查当前 RAM 用户是否仍有该 ECS 和 Workbench 的权限；
4. 实例存在但 `exec` 失败：保留命令的退出码、标准输出和错误输出，停止部署并先排查；
5. 不要因为 Workbench 失败就自动改用交互式 SSH，也不要绕过失败的部署前检查。

## 13. 每次更新代码的标准流程

### 13.1 推荐：项目内自动部署入口

本地已配置阿里云 Workbench CLI 后，在 Windows PowerShell 中从仓库根目录运行：

```powershell
.\deploy\scripts\deploy-production.ps1 -TargetCommit <已经推送到 origin/main 的完整 commit SHA>
```

省略 `-TargetCommit` 时，脚本使用本地 `HEAD`，但仍要求本地位于 `main`、没有未提交的已跟踪文件，且 `origin/main` 与本地 `HEAD` 完全一致。未跟踪的本地导入数据不会被上传或删除。

脚本固定执行以下安全流程：

1. 验证本地 `main`、目标提交与 `origin/main` 一致；
2. 通过 Workbench CLI 以 root 身份检查生产工作区、远端目标提交、服务、磁盘和内存；
3. 在 `/var/backups/jyansou/` 创建带 commit 与时间戳的 PostgreSQL 自定义格式备份，并设为 `0600`；
4. 使用 `git pull --ff-only` 更新，不允许强制覆盖生产目录；
5. 使用 `--no-cache-dir` 安装锁定的生产依赖，避免在仓库中生成 `.cache/`；
6. 加载 `/etc/jyansou/jyansou.env`，运行 Django 检查、迁移计划、迁移和静态文件收集；
7. 重启 `jyansou`，检查 Django、Nginx、PostgreSQL、API、总后台、雀庄后台、目标提交和生产工作区。

只查看将执行的远程命令、不实际部署：

```powershell
.\deploy\scripts\deploy-production.ps1 -TargetCommit <完整 commit SHA> -DryRun
```

任何阶段返回非零状态时脚本立即停止。不得跳过失败步骤、执行 `git reset --hard` 或自动回滚数据库；应保留脚本输出和备份路径，先判断失败发生在拉取前、迁移前还是重启后。

服务器部署不会上传微信小程序代码。小程序 UI 更新仍需在微信开发者工具中上传体验版，完成测试后再提交审核并发布。

### 13.2 备用：服务器内手工部署

先备份数据库，再更新：

```bash
sudo install -d -o postgres -g postgres -m 0700 /var/backups/jyansou
sudo -u postgres pg_dump -Fc -f /var/backups/jyansou/before-deploy.dump jyansou
cd /srv/jyansou
sudo -u jyansou git pull --ff-only origin main
sudo -u jyansou /srv/jyansou/backend/.venv/bin/pip install -r /srv/jyansou/backend/requirements-prod.txt
cd /srv/jyansou/backend
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py check'
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py migrate'
sudo -u jyansou bash -c 'set -a; source /etc/jyansou/jyansou.env; set +a; .venv/bin/python manage.py collectstatic --noinput'
sudo systemctl restart jyansou
sudo systemctl status jyansou --no-pager
curl https://api.gumiao.com.cn/api/v1/health/
```

`git pull --ff-only` 若失败，不要强制覆盖服务器目录；先停止更新并查明服务器是否存在未提交改动。

## 14. 上线前最终清单

- [ ] ICP 备案已生效，三个子域名解析正确
- [ ] 安全组只开放必要端口，SSH 来源受限
- [ ] 生产环境文件权限为 `0640`，无示例密码
- [ ] PostgreSQL 使用独立强密码，测试数据未迁移
- [ ] `manage.py check`、迁移和静态文件收集成功
- [ ] Gunicorn 由 systemd 托管且开机启动
- [ ] Nginx 三个域名路由和权限边界正确
- [ ] HTTPS、证书续期演练和生产健康检查通过
- [ ] 微信合法域名已配置，体验版启用域名校验
- [ ] 完成超级后台、雀庄后台、小程序核心流程真机回归
- [ ] 已设置 PostgreSQL 定时异机备份、ECS 快照和恢复演练
- [ ] 已确认日志查看、告警联系人和故障回滚负责人
