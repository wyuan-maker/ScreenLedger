# Android 端构建说明

本机当前没有安装 Android SDK，因此 APK 需要在装有 Android Studio 的环境中构建。源码本身是完整的 Kotlin 工程。

## 前置条件

- Android Studio（Hedgehog 2023.1 或更新）
- Android SDK Platform 34 + Build Tools 34.x
- JDK 17（Android Studio 自带即可）
- 一台 Android 8.0+ 真机或模拟器

## 构建步骤

1. 用 Android Studio 打开本目录（`android/`），等待 Gradle Sync 完成。
2. 连接手机，开启「开发者选项 → USB 调试」。
3. 点击 Run，选择设备；或执行：
   ```bash
   cd android
   gradle assembleDebug
   ```
   APK 输出在 `app/build/outputs/apk/debug/app-debug.apk`。
4. 首次打开 App 时，按弹窗引导开启「使用情况访问权限」（设置 → 应用 → 特殊应用权限 → 使用情况访问）。不授权不会采集任何数据。
5. Android 13+ 还需允许通知，用于前台服务的常驻提示。

## 数据位置

- 数据库：`/data/data/com.example.screentime/databases/usage.db`
- 图表界面与 Windows 端完全一致，来自 `app/src/main/assets/ui/`（由 `shared/ui/` 同步而来）。
- 若修改了共享 UI，需重新复制：
  ```bash
  cp -f ../shared/ui/* app/src/main/assets/ui/
  ```
  然后重新构建 APK。

## 已知平台限制

- 国产 ROM 的省电策略可能杀掉后台服务，请在系统设置中把本应用加入电池优化白名单 / 允许后台运行。
- `UsageStatsManager` 只能拿到包名级别的前台事件；系统应用同样计入（按应用名称显示）。
- 屏幕熄灭期间不计时，由屏幕广播与 UsageEvents 共同判断。
