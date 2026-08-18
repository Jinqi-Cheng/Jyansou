# 谷喵雀庄助手：小程序本地联调指南

本文包含两种测试方式：使用演示令牌验证普通接口，以及使用真实微信身份验证登录入口。

## 1. 启动后端

打开 PowerShell：

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\Activate.ps1
python manage.py runserver
```

保持这个窗口运行。浏览器访问 `http://127.0.0.1:8000/api/v1/health/`，看到 `status: ok` 即表示后端已启动。

## 2. 生成演示玩家和测试令牌

再打开一个 PowerShell：

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\Activate.ps1
python manage.py seed_demo_data
```

命令会准备“演示雀庄”和四名演示玩家。复制输出最下方的测试令牌；每次重新运行都会生成一个新令牌。

## 3. 在微信开发者工具中导入项目

导入目录：

```text
D:\code\Jyansou\miniprogram
```

项目已经配置正式 AppID。开发者工具的“详情—本地设置”中，应勾选“不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书”。该选项仅用于本地开发。

## 4. 设置本地测试登录

在微信开发者工具底部打开“调试器—Console”，粘贴下面这行，把 `在这里粘贴令牌` 替换为刚复制的完整令牌：

```javascript
wx.setStorageSync("gumiaomahjong_access_token", "在这里粘贴令牌")
```

按回车后点击工具栏“编译”，再打开底部“我的”页。

## 5. 正确结果

“我的”页应该显示：

- 玩家 ID：`demo_east`；
- 当前雀庄：`演示雀庄`；
- 状态：`正常`；
- 段位、PT、R 值和总对局数等后端真实数据。

在页面下拉可重新读取数据。点击“退出本地测试登录”会清除开发者工具中的测试令牌，并返回等待测试登录状态。

## 6. 验证数据确实来自后台

1. 浏览器打开 `http://127.0.0.1:8000/admin/`；
2. 使用超级管理员登录；
3. 打开“玩家”，编辑 `demo_east`；
4. 保存后回到开发者工具，在“我的”页面下拉刷新；
5. 页面应显示后台修改后的数据。

## 常见问题

### 页面提示“无法连接本地后端”

确认运行后端的 PowerShell 没有关闭，并且浏览器能打开健康检查地址。

### 页面提示令牌无效或又变成未登录

重新运行 `python manage.py seed_demo_data`，将新令牌再次写入开发者工具本地存储。

### 真机预览无法访问

这是正常现象。手机中的 `127.0.0.1` 指向手机自身，不是电脑。本阶段只在微信开发者工具模拟器中测试；部署 HTTPS 服务器后再进行真机联调。

## 安全边界

- 测试令牌只保存在微信开发者工具本地存储中，不写进项目文件。
- AppSecret 不用于本阶段，也不能写入代码或提交到 Git。
- 以后接入微信登录时，AppSecret 只放在服务器环境变量中，由后端读取。

## 测试真实微信登录入口

真实微信登录会调用微信服务器，因此必须先重置此前暴露过的 AppSecret。新 AppSecret 不要写入项目，也不要发送到聊天中。

### 1. 在当前 PowerShell 临时配置微信密钥

先关闭正在运行的 Django 服务，再在准备启动后端的同一个 PowerShell 中执行：

```powershell
$env:WECHAT_MINIPROGRAM_APP_ID="wxee46eb38da411b59"
$env:WECHAT_MINIPROGRAM_APP_SECRET="在这里填写重置后的新密钥"
cd D:\code\Jyansou\backend
.\.venv\Scripts\Activate.ps1
python manage.py migrate
python manage.py runserver
```

这些变量只在当前 PowerShell 窗口有效，关闭窗口后不会保留，也不会进入 Git。

如果使用 PyCharm 启动 Django，也可以在运行配置的“环境变量”中添加同名的两个变量。`.idea` 目录已被 Git 忽略，但仍不要把密钥截图或发送给其他人。

### 2. 清除之前的演示登录

在微信开发者工具的“调试器—Console”中执行：

```javascript
wx.removeStorageSync("gumiaomahjong_access_token")
```

点击顶部“编译”。小程序应自动进入“我的”页面，并显示“微信一键登录 / 注册”。

### 3. 点击微信登录

点击“微信一键登录 / 注册”。第一次使用当前微信时，正确结果是：

```text
微信身份验证成功
这是一个尚未注册的微信账号……
```

这表示完整链路已经跑通：小程序取得临时 code、Django 与微信服务器完成交换、后端建立了一个 15 分钟有效的注册会话。OpenID、session_key 和 AppSecret 都不会返回到小程序。

当前阶段尚未显示玩家 ID、手机号和雀庄表单，这是下一开发步骤。

### 常见错误

- “微信登录服务暂未配置”：运行 Django 的进程没有读到两个微信环境变量，设置后必须重启后端。
- “微信登录凭证无效或已过期”：重新点击登录；`wx.login` 的 code 只能使用一次。
- “无法连接本地后端”：确认 Django 仍在运行，并且开发者工具启用了本地不校验合法域名。
