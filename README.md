# Pace · Garmin 个人训练看板

Pace 是单人使用的响应式 Web 看板。它通过 Garmin Connect 官方 Personal API 读取睡眠、心率变异性（HRV）、身体电量、静息心率和训练记录。概览汇总今日训练、周月跑量、身体状态和最近一次跑步，训练页可在统计与跑步记录之间切换。连接前会显示明确标注的示例数据。

## 跑步训练工作流

- **跑步记录**：从 Garmin 分页读取跑步历史。点开记录后通过 Garmin 官方 FIT SDK 解析原始文件，展示配速、心率、步频和设备记录的海拔、功率。分公里以 FIT 累计距离和计时事件估算，设备圈和 Garmin 汇总另外显示。心率区间按当前 Garmin 跑步区间计算，缺少 FIT 或传感器记录时显示可用指标。
- **跑量统计**：本周从周一开始，本月和本年从首日开始，统计截至看板时区的今天。只累计 Garmin 分类为跑步的活动，包含越野跑和跑步机。跑步次数与时长分别显示，缺少距离的活动会标注。趋势默认显示跑量，也可以切换跑步时长、总运动时长和 Garmin 负荷。
- **训练计划**：设定 5 公里、10 公里、半马或全马，填写比赛日期、目标完赛时间和每周跑步天数。可填写当前周跑量和近期比赛或测验成绩。训练配速用近期参考成绩的等效时间估算，目标比赛配速由目标完赛时间换算。课表按基础、专项、减量和比赛周安排，显示热身、主训练、组间慢跑和放松。没有可用成绩时使用 RPE（1–10 分主观用力程度）。
- **训练和身体趋势**：用 7 天、1 个月、3 个月或 1 年查看 Garmin 记录。短范围逐天显示，3 个月按周、1 年按月汇总；首次打开长范围会在后台补同步历史。身体信号仍用近期中位数与此前 21 天的个人中位数对比，每项需要近期至少 3 天和基线至少 7 天的记录。
- **跑步指标与教练点评**：训练趋势页分别显示 Garmin 记录、手动阈值和近 42 天的训练参考配速。训练参考使用合格的路跑比赛或高强度活动分段估算一小时等效配速，按新旧、持续时长和成绩来源加权，随同步更新。自动处方至少需要一项持续 30 分钟的比赛成绩，或两天有效表现且至少一项持续 30 分钟。手动阈值仍优先用于指标展示，阈值心率使用 Garmin 或手动记录。跑步复盘结合分组、提速持续性、心率采样覆盖和地形，给出可执行的下一课建议。
- **间歇课表库**：在训练计划下方按训练目的查找短重复、有氧间歇、阈值巡航、比赛专项、坡跑和法特莱克。平路课表提供组数、配速、组时和恢复，坡跑与法特莱克用时长和体感强度指导。可用阈值配速、5 公里或英里成绩校准，并展开当前训练的速查表。按近期周跑量控制主要快段距离，换算为参考，课表设置可独立编辑。

进阶分析的产品组织参考了 [RQ 跑力的公开功能介绍](https://apps.apple.com/tw/app/id1220263579)、[TrainingPeaks 训练阈值说明](https://help.trainingpeaks.com/hc/en-us/articles/204071934-How-to-Calculate-Threshold-Values-for-Power-Heart-Rate-or-Pace) 和 [V.O2 训练强度定义](https://vdoto2.com/learn-more/training-definitions)。

页面层级参考了 [Keep](https://apps.apple.com/cn/app/id952694580) 的记录与训练安排，以及 [Sigma](https://apps.apple.com/us/app/id6743433033) 的分周期跑步汇总。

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

### 常驻托管

中国内地云主机可用 [Linux 常驻部署配置](deploy/linux/) 运行微信小程序后端。该配置通过 systemd 管理 Gunicorn，通过 Caddy 提供 HTTPS，并把加密数据保存在独立目录。

`render.yaml` 配置了 Render 新加坡的付费常驻 Web 服务、1 GB 持久磁盘和一个 Gunicorn worker。在 Render 创建 Blueprint 时选择本仓库的 `main` 分支，检查费用后再确认创建。服务会随 `main` 的更新自动部署，磁盘会保留现有数据。Render 为服务提供 HTTPS，并在首次创建时生成 `PACE_ACCESS_PASSWORD`。从服务的 Environment 页面取得密码后，以用户名 `pace` 登录看板。公开的 `/healthz` 仅返回固定的服务状态。

迁移现有安装时，通过主机的私有通道备份并恢复 `state.enc` 及对应的 `storage.key`（或配置原 `PACE_ENCRYPTION_KEY`），在目标服务停止写入时恢复到 `PACE_DATA_DIR`，再重启并验证同步。全新安装可通过看板重新连接 Garmin。

手机浏览器可直接打开看板，支持通过浏览器菜单添加到主屏幕。

## Android

[Android 测试版](android/) 支持 Android 8.0 及以上，内置离线示例。可连接自己的 Pace HTTPS 后端，继续使用现有 Garmin 同步和训练分析。

## 微信小程序

`miniprogram/` 是个人版原生微信小程序，与网页版使用同一个 Flask 服务和加密数据。微信账号首次用绑定码认领这个实例，之后可使用微信登录。一个实例只绑定一个微信所有者。

1. 在微信公众平台注册小程序并取得 AppID。开通符合所选服务类目的账号，准备符合微信要求的 HTTPS 请求域名，按平台要求完成备案和用户隐私保护指引。
2. 在常驻后端配置 `PACE_ACCESS_PASSWORD`、`PACE_WECHAT_APP_ID` 和 `PACE_WECHAT_APP_SECRET`。服务器首次认领时还需 `PACE_WECHAT_ENROLLMENT_CODE`，可用 `openssl rand -hex 24` 生成。绑定成功后可以从服务器配置中移除此码。凭证只存后端密钥配置或私有环境变量。后端保持一个 Gunicorn worker、持久化 `PACE_DATA_DIR` 和 HTTPS。将后端域名添加至小程序的 request 合法域名。
3. 在仓库根目录运行 `node miniprogram/prepare.mjs`，从网页共用代码生成间歇课表模块。在 `miniprogram/config.js` 填写后端 HTTPS 地址，再在微信开发者工具导入 `miniprogram/`。项目配置使用 Pace 的公开 AppID，后端的 `PACE_WECHAT_APP_ID` 应使用同一个值。
4. 在微信开发者工具和真机打开小程序，用绑定码登录，连接 Garmin，核验每日同步、全年趋势、跑步详情和比赛课表。在微信公众平台上传体验版，完成隐私、类目和审核后发布。

[微信公众平台](https://mp.weixin.qq.com/) · [网络配置](https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html) · [用户隐私保护](https://developers.weixin.qq.com/miniprogram/dev/framework/user-privacy/)

[Garmin Personal API 文档](https://developer.garmin.com/gc-developer-program/personal/personal-api/)
