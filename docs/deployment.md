# 谷喵生产环境部署记录

> 最后更新：2026-08-20

本文记录已经确认的生产环境资源、域名用途和上线前事项。任何密码、私钥、微信 AppSecret、Django Secret Key 或数据库凭据都不得写入本文或提交到 Git。

## 已购资源

- 云服务商：阿里云
- 云服务器：ECS，2 vCPU / 2 GiB / 3 Mbps
- 公网 IPv4：`8.156.67.151`
- 目标操作系统：Ubuntu 24.04 LTS 64 位（x86_64）
- 主域名：`gumiao.com.cn`

## 域名规划

以下域名已经完成 DNS 解析：

| 域名 | 用途 |
| --- | --- |
| `gumiao.com.cn` | 暂不配置网页内容，后续作为产品主页 |
| `www.gumiao.com.cn` | 暂不配置网页内容，后续跳转至主域名 |
| `api.gumiao.com.cn` | 小程序 API 与接口文档 |
| `admin.gumiao.com.cn` | 平台超级后台，仅超级管理员使用 |
| `venue.gumiao.com.cn` | 雀庄后台，供雀庄老板和运营人员使用 |

`admin` 与 `venue` 必须是独立入口和独立权限边界，但现阶段可以复用同一个 Django 项目、PostgreSQL 数据库、Gunicorn 服务和 ECS，由 Nginx 按请求域名分流。

## HTTPS 方案

现阶段不购买商业 SSL 证书。服务器部署完成后，使用 Let's Encrypt 和 Certbot 免费申请并自动续期，一张证书覆盖：

- `api.gumiao.com.cn`
- `admin.gumiao.com.cn`
- `venue.gumiao.com.cn`

主域名与 `www` 开始提供网页内容时，再加入证书。部署时必须验证 Certbot 自动续期：

```bash
sudo certbot renew --dry-run
```

## 上线前待办

- [ ] 确认服务器使用 Ubuntu 24.04 LTS 64 位（x86_64）
- [ ] 完成 `gumiao.com.cn` ICP 备案
- [ ] 安装并配置 Nginx、Python、Gunicorn 和 PostgreSQL
- [ ] 将 SQLite 数据库配置迁移为 PostgreSQL
- [ ] 配置 `api`、`admin`、`venue` 三个 Nginx 站点，将 `admin` 和 `venue` 分别转发至独立 Django Admin 入口
- [ ] 申请 Let's Encrypt 证书并验证自动续期
- [ ] 将微信小程序合法请求域名设置为 `https://api.gumiao.com.cn`
- [ ] 配置生产环境变量和密钥，不写入代码仓库
- [ ] 配置数据库异机备份、ECS 快照和日志轮转
- [ ] 安全组仅向公网开放 80/443，SSH 仅允许可信来源
