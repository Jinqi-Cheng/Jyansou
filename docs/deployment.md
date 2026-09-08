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

逐项替换 `DJANGO_SECRET_KEY`、`POSTGRES_PASSWORD`、`WECHAT_MINIPROGRAM_APP_ID`、`WECHAT_MINIPROGRAM_APP_SECRET`。不得保留任何 `replace-with-...` 示例值。Django 和数据库随机密钥建议都用上面的 `secrets.token_urlsafe(64)` 生成，避免环境文件中出现空格或 Shell 特殊字符。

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

## 12. 每次更新代码的标准流程

### 12.1 推荐：项目内自动部署入口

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

### 12.2 备用：服务器内手工部署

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

## 13. 上线前最终清单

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
