# 后台 API 本地测试指南

本文用于在尚未申请微信小程序 AppID 时，本地测试玩家、雀庄、对局和战绩 API。

## 1. 创建 Django Admin 管理员

Django 不提供默认管理员账号或默认密码。第一次使用时，在 PowerShell 中运行：

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\python.exe manage.py createsuperuser
```

按照提示设置用户名、邮箱和密码。密码输入时窗口不会显示字符，这是正常现象。

## 2. 启动后端

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\python.exe manage.py runserver
```

保持这个窗口开启。浏览器访问：

- 健康检查：<http://127.0.0.1:8000/api/v1/health/>
- 平台总后台：<http://127.0.0.1:8000/admin/>
- 雀庄后台：<http://127.0.0.1:8000/venue/>
- 公开雀庄接口：<http://127.0.0.1:8000/api/v1/venues/>

## 3. 创建演示玩家和测试令牌

另开一个 PowerShell 窗口，运行：

```powershell
cd D:\code\Jyansou\backend
.\.venv\Scripts\python.exe manage.py seed_demo_data
```

命令会创建：

- 一个演示雀庄；
- `demo_east`、`demo_south`、`demo_west`、`demo_north` 四名玩家；
- `demo_east` 的一个测试登录令牌。

复制命令最后输出的令牌，并执行：

```powershell
$token = "把令牌粘贴到这里"
$headers = @{ Authorization = "Bearer $token" }
```

令牌明文只会在生成时显示一次。重新执行 `seed_demo_data` 可以生成新的令牌。

## 4. 测试“我的”

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v1/me/" `
  -Headers $headers |
  ConvertTo-Json -Depth 8
```

应当看到 `demo_east`、当前雀庄、空白段位和零场战绩。

## 5. 测试同雀庄玩家搜索

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v1/players/?keyword=demo" `
  -Headers $headers |
  ConvertTo-Json -Depth 8
```

应当返回四名演示玩家，不会返回其他雀庄或待认证玩家。

## 6. 创建自动摸风对局

```powershell
$createBody = @{
  players = @(
    "demo_east",
    "demo_south",
    "demo_west",
    "demo_north"
  )
  automatic_seating = $true
} | ConvertTo-Json

$match = Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/matches/" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body $createBody

$match | ConvertTo-Json -Depth 8
```

应当返回一个 UUID 对局 ID，以及互不重复的东、南、西、北座位。

## 7. 查询当前对局

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v1/matches/current/" `
  -Headers $headers |
  ConvertTo-Json -Depth 8
```

应当返回刚才创建的进行中对局。

## 8. 提交四人得分

```powershell
$scoreBody = @{
  scores = @{
    demo_east  = 40000
    demo_south = 30000
    demo_west  = 20000
    demo_north = 10000
  }
} | ConvertTo-Json

$result = Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/matches/$($match.id)/scores/" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body $scoreBody

$result | ConvertTo-Json -Depth 8
```

应当看到：

- 对局状态变为 `COMPLETED`；
- 四名玩家顺位为 1～4；
- `rating_calculation_status` 为 `COMPLETED`；
- `score_submitted_by` 为第一次成功提交成绩的玩家 ID；
- `is_valid` 为 `true`；
- 四名玩家的 PT、段位、R 和总对局数统计已在同一事务中完成更新。

可以把任意一个分数改成错误值，验证总分不等于 `100000` 或分数不是 `100` 的整数倍时接口会拒绝提交。也可以提交四个 `25000`，确认同分顺位按东、南、西、北确定。

## 9. 查询战绩和统计

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v1/records/" `
  -Headers $headers |
  ConvertTo-Json -Depth 8

Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v1/statistics/" `
  -Headers $headers |
  ConvertTo-Json -Depth 8
```

战绩中应当出现刚完成的对局；`demo_east` 的总对局数和一位次数应当变成 1。

## 10. 当前接口

| 方法 | 地址 | 用途 |
| --- | --- | --- |
| POST | `/api/v1/auth/wechat/login/` | 使用 `wx.login` code 登录或取得短期注册票据 |
| POST | `/api/v1/auth/wechat/register/` | 使用注册票据完成新玩家资料或按手机号认领历史档案 |
| GET | `/api/v1/health/` | 后端健康检查 |
| GET | `/api/v1/venues/` | 可选择的雀庄 |
| GET | `/api/v1/me/` | 当前玩家信息 |
| POST | `/api/v1/me/use-default-rating/` | 等待中的老玩家填写新 ID、手机号并恢复为新玩家默认值 |
| PUT / PATCH | `/api/v1/me/current-venue/` | 切换当前雀庄；小程序使用 PUT |
| GET | `/api/v1/players/?keyword=` | 搜索同雀庄玩家 |
| POST | `/api/v1/matches/` | 创建对局 |
| GET | `/api/v1/matches/current/` | 查询进行中对局 |
| GET | `/api/v1/matches/{id}/` | 查询对局详情 |
| POST | `/api/v1/matches/{id}/scores/` | 提交四人得分 |
| GET | `/api/v1/records/` | 查询历史战绩 |
| GET | `/api/v1/statistics/` | 查询段位和战绩统计 |
