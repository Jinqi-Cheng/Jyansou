# 谷喵雀庄助手

面向立直麻将雀庄的微信计分与战绩系统（代码仓库名：Jyansou）。当前仓库包含：

- 原生 TypeScript 微信小程序；
- Django 5.2 LTS 后端与工作人员管理后台；
- REST API；
- SQLite 本地开发数据库；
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
│  └─ venues/               雀庄
├─ miniprogram/             原生微信小程序
└─ docs/requirements.md     产品需求文档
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

后台地址：

```text
http://127.0.0.1:8000/admin/
```

首次使用时先执行 `createsuperuser` 创建平台管理员。登录后台后，建议按以下顺序建立测试数据：

1. 创建雀庄；
2. 创建雀庄工作人员账号；
3. 创建玩家并选择当前雀庄；
4. 在“玩家段位”中录入老玩家初始段位；
5. 创建测试对局，并在同一页面录入四名对局成员。

普通工作人员只能查看和管理自己雀庄范围内的数据；雀庄基础资料由超级管理员维护。创建玩家后，系统会自动建立空白段位档案、统计档案以及当前雀庄所属关系。

当前同点顺位、PT、段位升降和 R 值公式尚未确认。后台已经保留对应字段和版本记录，但在规则确认前不会伪造计算结果。

运行检查和测试：

```powershell
python manage.py check
python manage.py test
```

本地开发时，可以使用演示玩家和测试令牌调用 API。完整步骤见 [后台 API 本地测试指南](docs/api-testing.md)。

超级管理员和雀庄员工使用同一个后台地址，但菜单和数据范围不同。完整验证步骤见 [后台权限测试指南](docs/admin-testing.md)。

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

小程序已接入 `wx.login` 的后端安全交换流程：已注册微信可以获得玩家登录令牌，未注册微信会获得短期注册票据，并进入资料完善引导。

AppSecret 不得写入代码、配置示例或提交到 Git。正式接入微信登录时，只能通过服务器环境变量提供。

## 环境变量

后端支持以下环境变量，示例见 `backend/.env.example`：

- `DJANGO_DEBUG`
- `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS`
- `WECHAT_MINIPROGRAM_APP_ID`
- `WECHAT_MINIPROGRAM_APP_SECRET`

生产环境不得使用示例密钥。

## 文档

- [产品需求文档](docs/requirements.md)
- [小程序本地联调指南](docs/miniprogram-testing.md)
- [后台 API 本地测试指南](docs/api-testing.md)
- [后台权限测试指南](docs/admin-testing.md)

完整需求请参阅 [docs/requirements.md](docs/requirements.md)。
