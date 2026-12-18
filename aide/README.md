# 积分手账 · AIDE 工程（纯 Java，无插件）

AIDE 不支持 Chaquopy 那类 Gradle 插件，所以这里另给一份 **AIDE 能直接编译**的工程：
Java 实现一个极简本地 HTTP 服务 + 任务引擎，前端仍是同一套 `assets/web`。
装好后点图标即用，不依赖 DSH、Termux、浏览器。

## 结构与对应关系

```
aide/
  AndroidManifest.xml        旧式清单（package / 权限 / 前台服务）
  res/values/strings.xml     应用名
  res/drawable/ic_launcher.png
  assets/web/                前端（index.html、app.js、style.css…）
  src/icu/dshapi/gtintegral/
    MainActivity.java        启动服务，WebView 全屏加载 127.0.0.1:8787
    ServerService.java       前台服务：起 HTTP + 每 60 秒调度一次
    MiniHttpd.java           极简 HTTP 服务与 /api/v1 路由 + 静态资源
    Engine.java              任务引擎（各分项、拟人节流、日志）
    GtApi.java               平台接口：换票、积分、内容、点赞、分享、留言、视频、步数
    Store.java               SharedPreferences 存令牌/设置/日志/每日快照
```

## AIDE 构建步骤

1. 安装 AIDE（应用商店或官网），打开后允许存储权限。
2. 把 `aide/` 整个目录拷到手机，例如 `/sdcard/AIDE/gt-integral`。
3. AIDE 首页 → **打开项目** → 选中该目录（它是旧式 Android App 项目，不需要 Gradle）。
4. 右上角菜单 → **Project → Build → Build Debug APK**（或直接点运行 ▶）。
5. 首次会解包 SDK，约 1–3 分钟；成功后 APK 在项目内 `bin/` 或提示安装。

若 AIDE 要求新建项目：先新建一个 **Android App（Java，不要选 Gradle）**，
包名填 `icu.dshapi.gtintegral`，然后把 `src/`、`res/`、`assets/`、`AndroidManifest.xml`
四个内容覆盖进去，再构建。

## 运行要点

- 首次打开给通知权限（前台服务要挂常驻通知）。
- 设置 → 应用 → 积分手账 → 电池 → 不限制，避免后台被清。
- 绑定：在「我的 → 管理绑定」粘贴微信里复制的授权链接（含 `code=`），5 分钟内有效。
- 数据存在应用私有 SharedPreferences，卸载才丢。

## 能力对照

| 能力 | AIDE 版（Java） | Chaquopy 版 / 网页版 |
|---|---|---|
| 签到 / 阅读 / 时长 / 视频 / 点赞 / 分享 / 留言 / 步数 | 支持 | 支持 |
| 积分看板、趋势、日志 | 支持 | 支持 |
| 拟人节律 | 简化版（随机间隔与跳过） | 完整版（对数正态分布等） |
| 推送提醒 | 不支持 | 支持 |
| 授权码换票绑定 | 支持 | 支持 |

需要完整拟人节律与推送时，用网页版；只想要一个独立 App 用，AIDE 版足够。