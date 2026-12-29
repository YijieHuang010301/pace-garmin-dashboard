# Pace for Android

Pace 的 Android 测试版复用现有响应式看板。首次打开显示离线示例，可以查看跑量、训练计划、身体趋势和跑步分析。顶部「连接」可以填写自己的 Pace HTTPS 后端地址，用看板密码登录并连接 Garmin。临时的 ChatGPT 私有预览可以从同一菜单在手机浏览器打开。

## 构建安装包

需要标准 JDK、Android SDK Platform 35、Build-Tools 35.0.0 和装好 Pace 依赖的 Python 虚拟环境。设置 `ANDROID_SDK_ROOT` 后，从仓库根目录执行：

```sh
android/build_apk.sh
```

如需加入现有私有预览入口，在构建时设置 `PACE_ANDROID_PREVIEW_URL`。它须是无需在 URL 中携带密钥的 HTTPS 地址。可以用 `PACE_ANDROID_PYTHON` 指定 Python 路径。构建会用独立的空数据目录导出合成示例，并把签名后的测试包写入 `android/build/Pace-Android-test.apk`。包支持 Android 8.0 及以上。

测试签名密钥只留在本机构建目录。如需在同一安装上覆盖升级，保留原测试签名。正式分发应使用独立的发布签名并升级版本号。
