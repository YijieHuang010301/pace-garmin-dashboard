# Pace · Garmin 个人训练看板

Pace 是单人使用的响应式 Web 看板。它通过 Garmin Connect 官方 Personal API 读取睡眠、心率变异性（HRV）、身体电量、静息心率和训练记录。首页用少量关键指标概括恢复状态，并结合近期活动给出当日和接下来七天的训练建议。连接前会显示明确标注的示例数据。

## 连接 Garmin

1. 在 Garmin Connect 网页登录后，生成个人 API 密钥。按账户地区选择 [国际版](https://connect.garmin.com/app/settings/personalApiToken) 或 [中国区](https://connect.garmin.cn/app/settings/personalApiToken)。
2. 在 Pace 中打开 **连接 Garmin**，选择同一账户地区，然后粘贴密钥并同步。首次同步会读取最近 28 天的记录。
3. 使用 **立即同步** 手动获取新数据，或在 **设置** 中编辑每日自动同步时间、时区和训练目标。默认是本地时间 07:30。调度在服务器上运行，手机可以关闭页面。服务恢复后会检查当天是否需要补同步。
4. 密钥到期后，在 Garmin 生成新密钥，然后在 Pace 中更新。需要撤销密钥时，在 Garmin Connect 中删除即可。

训练计划在看板内生成。Garmin 接入为只读。实时数据取决于设备已上传到 Garmin 的记录和设备提供的指标。

## 运行

需要 Python 3.12 或更新版本。用一个 Gunicorn worker 运行，避免重复启动同步调度器。

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

在已限制为账号所有者访问的 HTTPS 反向代理后运行，例如 Codex Cloud 的私有预览：

```bash
PACE_TRUST_PRIVATE_PROXY=1 gunicorn --bind 0.0.0.0:3000 --workers 1 --threads 8 app:app
```

在其他主机使用时，设置 `PACE_ACCESS_PASSWORD` 作为私密的环境变量并配置 HTTPS。浏览器验证界面中的用户名填 `pace`，密码使用设置值。常驻自动同步需要持续运行的服务器与持久化存储。

默认的数据目录为 `private/`，可通过 `PACE_DATA_DIR` 指定目录。保存的连接信息、同步设置和健康记录经过加密。本机生成的加密密钥默认保存在同一私密目录，也可以通过 `PACE_ENCRYPTION_KEY` 从运行环境的密钥管理服务提供。备份或迁移时需同时保留加密密钥和数据文件。源代码仓库应排除密钥和健康数据。

手机浏览器可直接打开看板，支持通过浏览器菜单添加到主屏幕。

[Garmin Personal API 文档](https://developer.garmin.com/gc-developer-program/personal/personal-api/)
