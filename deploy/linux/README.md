# Pace 常驻部署

## 云主机和域名

微信小程序正式联调采用中国内地云主机、符合微信要求的 HTTPS 域名，以及已注册的微信小程序。云主机可使用腾讯云轻量应用服务器。先在购买页确认套餐可用于备案、首年总价及续费价格。系统选 Ubuntu 24.04 LTS，个人看板可从 2 GB 内存的套餐起步。

域名实名后按服务商流程办理 ICP 备案。在微信公众平台办理小程序备案，并核对服务类目、用户隐私保护指引与 request 合法域名要求。在 DNS 中把选定的子域名（例如 `pace.example.com`）指向服务器的公网 IP。云防火墙对外开放 TCP 80 和 443，SSH 仅限管理来源。应用内部通过回环地址监听 3000。

## 安装

在全新的云主机上，先安装 Caddy（使用其官方安装说明），再执行以下命令。已有系统时，沿用现有反向代理并合并本仓库的代理设置。

```sh
sudo apt-get update
sudo apt-get install -y git python3-venv
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin pace
sudo git clone https://github.com/YijieHuang010301/pace-garmin-dashboard.git /opt/pace
sudo python3 -m venv /opt/pace/.venv
sudo /opt/pace/.venv/bin/python -m pip install -r /opt/pace/requirements.txt
sudo install -d -m 0700 /etc/pace
sudo install -m 0600 /dev/null /etc/pace/pace.env
sudoedit /etc/pace/pace.env
```

在 `/etc/pace/pace.env` 配置以下变量。用密码管理器生成独立随机值。微信 AppSecret 在微信后台取得后直接填入这份服务器文件。

```ini
PACE_ACCESS_PASSWORD=你的随机网页密码
PACE_WECHAT_APP_ID=wx0e734583fc5e7e8b
PACE_WECHAT_APP_SECRET=你的微信AppSecret
PACE_WECHAT_ENROLLMENT_CODE=至少32字符的随机绑定码
```

将 `pace.service` 安装到 systemd。将仓库的 Caddyfile 合并到 `/etc/caddy/Caddyfile`，并把其中的 `pace.example.com` 换成已完成 DNS 配置的实际域名。然后检查配置并启动。

```sh
sudo install -m 0644 /opt/pace/deploy/linux/pace.service /etc/systemd/system/pace.service
sudo systemctl daemon-reload
sudo systemctl enable --now pace
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
```

## 验收

- 查看 `systemctl status pace`，从服务器以外访问 `https://实际域名/healthz`，确认 HTTPS 返回 `ok`。
- 确认匿名访问 `/api/dashboard` 返回 401，网页可用 `pace` 和网页密码登录。
- 在微信后台加入该 HTTPS 域名，在小程序配置填写同一地址，首次用绑定码登录。完成绑定后从服务器环境文件移除绑定码并重启 Pace。
- 在真机连接 Garmin 并手动同步，核对每日同步时间、时区、全年趋势和跑步详情。重启服务后确认已同步的数据仍可读取。
- 加密数据在 `/var/lib/pace`。迁移或备份时，通过私密通道一并保存 `state.enc` 和对应的 `storage.key`（或原加密密钥）。恢复时先停止服务，确保文件为 `pace` 所有、权限为 0600，再启动并验证。

[腾讯云轻量应用服务器](https://cloud.tencent.com/product/lighthouse) · [腾讯云备案](https://cloud.tencent.com/product/ba) · [Caddy 安装](https://caddyserver.com/docs/install)
