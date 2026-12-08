# 设置与账号（settings）

## 接口

```bash
# 读取设置（邮箱、注册时间、时区、提醒开关与时间、是否已配置模型密钥）
curl -b cookies.txt http://localhost:8000/api/settings

# 修改时区与提醒
curl -b cookies.txt -X PUT http://localhost:8000/api/settings \
  -H 'Content-Type: application/json' \
  -d '{"timezone":"Asia/Tokyo","reminder_enabled":true,"reminder_time":"21:30"}'

# 修改密码（当前会话保留，其他设备被强制下线）
curl -b cookies.txt -X POST http://localhost:8000/api/auth/password/change \
  -H 'Content-Type: application/json' \
  -d '{"current_password":"OldPassword1","new_password":"NewPassword2"}'

# 退出所有设备
curl -b cookies.txt -X POST http://localhost:8000/api/auth/logout-all

# 删除账号（需密码确认，数据随账号级联删除，不可恢复）
curl -b cookies.txt -X DELETE http://localhost:8000/api/auth/me \
  -H 'Content-Type: application/json' -d '{"password":"NewPassword2"}'
```

## 校验规则

- `timezone` 必须是 IANA 时区名，否则 `400 无效的时区`。时区同时决定「今天」的判定、连续打卡与提醒时间。
- `reminder_time` 必须是 `HH:MM`，否则 `422`；`7:05` 这类写法会被规范成 `07:05`。
- 新密码至少 8 位且同时含字母和数字；不能与当前密码相同；当前密码错误返回 `400`。

## 学习提醒

偏好存放在 `user_settings` 表。`ENABLE_SCHEDULER=true` 时，后端每
`REMINDER_POLL_SECONDS`（默认 300 秒）跑一次 `app/jobs/reminders.py: run_reminders`：

- 按用户时区判断当前本地时间是否已过 `reminder_time`；
- 当天还有未完成任务（今日或逾期）才发邮件，否则静默跳过；
- 每天最多一封，用 `last_reminder_date` 去重。

手动触发：

```bash
python -c "from app.jobs.reminders import run_reminders; print(run_reminders())"
```

邮件通道由 `EMAIL_PROVIDER` 决定（`console` / `resend` / `brevo`），与找回密码共用。
