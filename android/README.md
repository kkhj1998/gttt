# 积分手账 · Android APK 工程

一个真正独立的应用：桌面点图标 → 全屏界面，内部自带 Python 服务（Chaquopy），
不需要 DSH、不需要 Termux、不需要浏览器地址栏。

## 结构

```
android/
  settings.gradle           仓库与插件源（含 chaquo.com）
  build.gradle              AGP 8.5.2 + Chaquopy 16.0.0
  app/build.gradle          同步 ../app 与 ../web 到 Python 源目录，打包 Python 3.11
  app/src/main/
    AndroidManifest.xml     前台服务 + 全屏 WebView
    java/icu/dshapi/gtintegral/
      MainActivity.java     启动服务、等待端口、加载 http://127.0.0.1:8787/
      ServerService.java    前台服务，起 Python 里的 app.main
    res/                    应用名与图标
```

应用启动顺序：`MainActivity` 拉起 `ServerService` → 服务内 `Python.start()` →
`app.main.configure(db, 8787, "127.0.0.1")` → `main()` 起 HTTP 服务 → WebView 轮询端口后加载页面。
数据库在应用私有目录 `filesDir/gt.db`，卸载应用才会丢。

## 出 APK 的三条路

### 1. GitHub Actions（推荐，无需电脑）

1. 在 GitHub 新建仓库，把本项目（`gt-integral` 目录作为仓库根）上传。
2. 仓库会自带 `.github/workflows/android.yml`，push 后自动构建。
3. Actions → 最新一次运行 → Artifacts → 下载 `gt-integral-apk` → 解压得到 `app-debug.apk`。
4. 手机安装（允许“安装未知应用”）。

首次构建约 10–20 分钟（要下载 Chaquopy 的 Python 发行版与 Android SDK）；之后有缓存会快。

### 2. 手机上用 AndroidIDE 构建

1. 安装 AndroidIDE（开源，可在手机内装 SDK/JDK）。
2. 导入 `android/` 目录（Gradle 工程）。
3. 首次会提示安装 SDK 34 与 Build-Tools，同意后 Sync，再 Build → Build APK。
4. 产物在 `app/build/outputs/apk/debug/app-debug.apk`。

### 3. 本地命令行（有电脑时）

```sh
cd android
gradle assembleDebug     # Gradle 8.7 + JDK 17；Android SDK 34
```

## 安装后的两件事

- 首次打开给“通知”权限（前台服务保活要显示一条常驻通知）。
- 系统设置 → 应用 → 积分手账 → 电池 → 设为「不限制」，避免后台被杀。

## 与网页版的关系

网页版（本目录的 `app/` + `web/`）仍然可单独部署，两者共用同一套 Python 代码与前端资源；
APK 只是把两者装进一个应用进程，数据各自独立。