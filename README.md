# 谷喵雀庄助手

面向立直麻将雀庄的微信计分与战绩系统（代码仓库名：Jyansou）。当前仓库包含：

- 原生 TypeScript 微信小程序；
- Django 5.2 LTS 后端与工作人员管理后台；
- REST API；
- SQLite 本地开发数据库与 PostgreSQL 生产配置；
- 产品需求文档。

## 项目结构

```text
Jyansou/
├─ backend/                  Django、REST API 与管理后台
│  ├─ accounts/             后台账号、玩家与微信身份
│  ├─ audit/                审计记录
│  ├─ config/               Django 配置
│  ├─ matches/              对局
│  ├─ ratings/              段位、PT 与 R 值
│  ├─ broadcasts/           微信群播报 Outbox 与 Bot API
│  └─ venues/               雀庄
├─ bot_agent/               专用 Windows 微信 Bot 客户端
├─ miniprogram/             原生微信小程序
├─ docs/requirements.md     产品需求文档
└─ rules.md                 正式段位与评分规则 v1.0
```

## 后端开发

项目虚拟环境固定在 `backend/.venv`，不会修改系统 Python 环境。

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\Activate.ps1
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

健康检查地址：

```text
http://127.0.0.1:8000/api/v1/health/
```

本地后台地址：

```text
平台总后台：http://127.0.0.1:8000/admin/
雀庄后台：  http://127.0.0.1:8000/venue/
```

首次使用时先执行 `createsuperuser` 创建平台管理员。登录后台后，建议按以下顺序建立测试数据：

1. 创建雀庄；
2. 创建雀庄工作人员账号；
3. 在“历史玩家档案”中预录老玩家的手机号、段位、PT 和 R 值；段位使用固定下拉框选择，后台会校验段位与 PT；
4. 测试老玩家提交认领后，在“历史玩家档案”列表执行“确认绑定所选历史档案”；
5. 创建测试对局，并在同一页面录入四名对局成员。

普通工作人员只能查看和管理自己雀庄范围内的数据；雀庄基础资料由超级管理员维护。创建玩家后，系统会自动建立空白段位档案、统计档案以及当前雀庄所属关系。

段位与评分规则已经冻结为 `GM-RIICHI-4P-HANCHAN-V1`，详见 [rules.md](rules.md)。注册流程已经使用其中的新玩家默认值；完整对局结算算法将在下一开发阶段接入。

新玩家在小程序手动填写手机号，不使用短信验证码；提交前会二次确认，手机号仅用于后台查找。老玩家资料提前录入“历史玩家档案”，注册时按原手机号匹配，工作人员当面确认后才会正式绑定手机号和历史段位。正式手机号在全平台保持唯一。

运行检查和测试：

```powershell
python manage.py check
python manage.py test
```

本地开发时，可以使用演示玩家和测试令牌调用 API。完整步骤见 [后台 API 本地测试指南](docs/api-testing.md)。

超级管理员和雀庄员工使用两个独立后台入口。超级管理员通过总后台管理全部雀庄和玩家；雀庄工作人员通过雀庄后台管理自己的雀庄和玩家，不能访问其他雀庄数据。完整验证步骤见 [后台权限测试指南](docs/admin-testing.md)。

## 微信小程序开发

```powershell
cd D:\code\Jyansou\miniprogram
npm install
npm run typecheck
```

在微信开发者工具中导入：

```text
D:\code\Jyansou\miniprogram
```

`project.config.json` 已配置正式小程序 AppID。当前“我的”页面可用本地演示令牌读取真实后端数据，完整步骤见 [小程序本地联调指南](docs/miniprogram-testing.md)。

小程序已接入完整注册闭环：

- `wx.login` 由后端安全交换微信身份；
- 未注册微信使用短期一次性注册票据完成新/老玩家分流；
- 新玩家设置玩家 ID、手填手机号并选择当前雀庄，确认后立即启用；
- 新玩家按“新人、0 PT、R 1500”立即启用；
- 老玩家用原登记手机号匹配预录档案，工作人员后台确认后自动启用；
- 老玩家等待期间可以重新填写新 ID 和新手机号，放弃认领并按新玩家开始；
- “我的”只展示掩码手机号，玩家搜索和对手资料不展示手机号。
- 注册与认领二级页面统一在标题栏左侧提供向左箭头返回按钮，注册票据失效时自动回到登录页；普通用户界面不展示开发调试说明。

AppSecret 不得写入代码、配置示例或提交到 Git。正式接入微信登录时，只能通过服务器环境变量提供。

## 环境变量

后端支持以下环境变量，示例见 `backend/.env.example`：

- `DJANGO_DEBUG`
- `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_DATABASE_ENGINE`
- `WECHAT_MINIPROGRAM_APP_ID`
- `WECHAT_MINIPROGRAM_APP_SECRET`
- `WECHAT_BOT_API_TOKEN`
- `WECHAT_BOT_LEASE_SECONDS`

生产环境的完整模板位于 `deploy/env/production.env.example`，不得使用示例密钥。生产部署使用 `backend/requirements-prod.txt`，完整操作见部署指南。

## 文档

- [产品需求文档](docs/requirements.md)
- [正式段位与评分规则 v1.0](rules.md)
- [生产环境部署记录](docs/deployment.md)
- [主流程与前端 UI 完成后的优化清单](docs/deferred-improvements.md)
- [小程序本地联调指南](docs/miniprogram-testing.md)
- [后台 API 本地测试指南](docs/api-testing.md)
- [后台权限测试指南](docs/admin-testing.md)

完整需求请参阅 [docs/requirements.md](docs/requirements.md)。
