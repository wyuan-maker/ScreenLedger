# 屏幕使用时长监视器

Windows + Android 双端各自独立记录本设备屏幕使用时长，本地存储、可视化查看。

## Windows 端

### 启动

双击项目根目录的 `start.bat`。程序会缩到系统托盘，并自动打开看板页面。

- 看板地址：<http://127.0.0.1:8765/>
- 托盘菜单：打开看板 / 暂停记录 / 设置 / 退出
- 设置页可开关「开机自启」、修改数据保留时长（30/90/365 天/永久）、暂停记录

首次运行需要安装依赖：

```bash
python -m pip install -r windows/requirements.txt
```

### 数据

- SQLite 数据库：`data/windows/usage.db`
- 统计口径：屏幕亮起时，前台占用屏幕的应用/进程时长；后台不计；屏幕熄灭即停表；桌面与系统应用同样计入。
- 跨零点会话自动切分；异常关机后重启按最后心跳续接；过期数据按保留策略自动清理。

## Android 端

已打包 APK：`屏幕使用时长监视器-v1.0.0.apk`（项目根目录），可直接安装到 Android 8.0+ 手机。Kotlin 源码工程在 `android/`，构建细节见 [android/README.md](android/README.md)。

## 视图

| 视图 | 说明 |
| --- | --- |
| 每日时间轴 | 按天展示每个应用的占用时段，同一应用多段分别显示 |
| 应用排行与占比 | 今日 / 近 7 天 / 近 30 天应用时长排行 + 环形图 |
| 每日总时长趋势 | 7 / 30 / 90 天折线图 |
| 月历热力图 | 按当天总时长着色，点击日期跳转时间轴 |
| 日报 / 周报 | 总时长、Top 应用、占比与上一周期环比 |

## 目录结构

```
windows/     采集器、SQLite 存储、本地 API、托盘入口
shared/ui/   双端共用的零依赖 Web 看板（HTML/CSS/SVG 图表）
android/     Kotlin 客户端工程，assets/ui 由 shared/ui 同步
data/        运行时数据（已加入 .gitignore）
tests/       数据层与 API 自检脚本
docs/        需求文档
```

## 自检

```bash
python tests/test_storage.py
python tests/test_api.py
node --check shared/ui/app.js
```

## 隐私

所有数据仅存本机，不联网、不上传；不采集窗口标题文字、通知内容、输入内容或截图。
