# 广铁积分任务控制台（本机单用户版）

手机浏览器直接打开即可使用的积分任务控制台：今日积分总览、分项进度、任务开关、
挂机引擎、运行日志、广铁授权绑定、掉线提示。**无注册、无登录**，数据全部存在本机。

目标平台：`https://gt-wx.gtrmt.cn/?path=zd`（企业号页面，接口经微信网关鉴权）。

## 一、部署

纯标准库实现，零第三方依赖，Python 3.9+ 即可：

```sh
cd gt-integral
GT_PORT=8787 ./run.sh          # 默认拟人节律开启
# 浏览器打开 http://127.0.0.1:8787
```

环境变量：

日常三条命令（推荐用这个，不占终端）：

```sh
./start.sh      # 后台常驻，日志写 data/gt.log
./status.sh     # 看进程、接口、今日积分、引擎状态
./stop.sh       # 停止
tail -f data/gt.log   # 跟踪运行日志
```

换端口：`./start.sh 8790`。手机重启或进程被系统回收后，重新执行一次 `./start.sh` 即可，
数据在 `data/gt.db`，不会丢绑定与历史。

| 变量 | 默认 | 说明 |
|---|---|---|
| `GT_PORT` | 8787 | 监听端口 |
| `GT_HOST` | 0.0.0.0 | 监听地址 |
| `GT_DB` | `./data/gt.db` | SQLite 路径 |
| `GT_HUMAN` | 1 | 拟人节律开关，0 关闭 |
| `GT_GW` | `https://ali.gtrmt.cn:8895` | 换票网关 |
| `GT_BIZ` | `https://mgt.gtrmt.cn` | 业务接口 |
| `GT_TICK` | 60 | 调度扫描间隔（秒） |
| `GT_HEARTBEAT` | 180 | 单用户心跳间隔（秒） |

首次启动自动创建本机用户，位置 `data/gt.db`，重启不丢绑定与历史。

## 二、目录结构

```
app/db.py          SQLite 表结构与读写
app/security.py    口令哈希/会话签名（保留供扩展使用）
app/gt_client.py   平台接口客户端：换票、积分、内容、点赞、分享、留言、视频、步数
app/engine.py      挂机引擎：分项调度、作息、日志、掉线检测
app/humanize.py    拟人节律：时长/间隔分布、请求抖动、每日目标
app/push.py        Server酱 / PushPlus 推送
app/main.py        HTTP 服务与 /api/v1 路由
web/               手机端单页控制台（浅/深主题）
```

## 三、接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/site` | 站点信息（固定返回空，无注册） |
| GET | `/api/v1/status` | 总览：今日积分、分项、趋势、日志、设置 |
| POST | `/api/v1/task/start` / `stop` / `run` | 启停引擎 / 立即执行一轮 |
| POST | `/api/v1/settings` | 分项开关、阅读间隔、留言池与上限 |
| POST | `/api/v1/bind` | 粘贴授权链接（含 code）自动换票绑定 |
| POST | `/api/v1/bind/token` | 直接提交令牌（兼容旧 JWT） |
| POST | `/api/v1/bind/probe` | 令牌诊断（4 种鉴权方式逐一试） |
| POST | `/api/v1/bind/clear` | 解绑 |
| POST | `/api/v1/notify/test` | 推送测试并保存密钥 |
| POST | `/api/v1/theme` | 主题 |
| GET | `/api/v1/logs` / POST `/api/v1/logs/clear` | 日志 |

## 四、积分分项（每日上限 45）

| key | 名称 | 规则 | 上限 |
|---|---|---|---|
| signIntegral | 签到 | 每日一次 | 1 |
| clickIntegral | 阅读文章 | 每有效阅读一篇 | 8 |
| readingTimeIntegral | 阅读时长 | 每满 1 分钟 | 6 |
| readingVideoIntegral | 收看视频 | 每个有效观看 | 2 |
| readingVideoTimeCountIntegral | 视频时长 | 每满 1 分钟 | 6 |
| likeIntegral | 点赞 | 每 2 条 1 分 | 5 |
| shareIntegral | 分享 | 每篇分享 | 10 |
| commentIntegral | 留言 | 每条被采用 | 5 |
| stepIntegral | 每日步数 | 3000/5000 步各 1 分 | 2 |

合计 **45 分**（含步数 2 分）。

## 五、真实对接

1. 微信内打开 `https://gt-wx.gtrmt.cn/?path=zd`，进入企业号。
2. 点「获取授权链接」，跳转页点右上角「···」→「复制链接」。
3. 「我的 → 管理绑定」粘贴后点「一键绑定」，服务端取链接里的 `code` 换票。

### 两个域名的分工（关键）

| 用途 | 地址 |
|---|---|
| 授权码换票 `POST /wx/check` | `https://ali.gtrmt.cn:8895` |
| 业务接口 `/services/...` | `https://mgt.gtrmt.cn` |

`/wx/check` 入参 `{url, usercode:<code>, agentid:"1000031"}`，成功返回 `{user, token}`；
之后业务请求统一 `Authorization: Bearer <token>`。

踩坑记录（已修）：

- 业务请求打到网关会得到 `Cannot POST /services/...` 的 404 HTML；
- 授权码 5 分钟有效且只能用一次，过期返回 `invalid oauth_code`；
- `userIntegral` 分项字段为 `signIntegral/clickIntegral/...`；内容列表在 `value[]`，条目 id 是 `_cid`；
- 点赞/分享接口成功时 `retCode` 是 `"like success"` 这类文本，需按“含 success 即成功”判断；
- 阅读时长先调 `readingTimeIntegral` 打开计时会话拿 `id`，再分片 `addReadingTimeIntegral` 上报；
- 步数接口 `stepIntegral` 按当日 `_cid`（`日期-5000`、`日期-10000`）计分。

## 六、调度与拟人节律（`GT_HUMAN=1`）

- 作息窗口 06:40–23:05，边界 ±35 分钟低概率活动；
- 阅读间隔对数正态，8% 概率长时间离开；停留时长随标题长度右偏，12% 早退；
- 阅读前先点开详情；阅读时长分片上报（6–15 秒/片，片间 0.8–2.4 秒停顿）；
- 点赞先看详情再赞；点赞/分享/留言分别有 25%/30%/20% 概率本轮跳过；
- 点赞 1.5–12 分钟、分享 3–25 分钟、留言 20–90 分钟各自随机冷却；
- 每日目标固定为 45 分；
- 请求层复用 TLS 连接、同主机 ≥0.7 秒间隔、0.15–0.9 秒抖动、418/429/5xx 指数退避。

## 七、每日自动留言与作息

- 留言池最多 20 条，留空则使用内置文案；
- 每日上限 1–5，默认 5；冷却 20 分钟起；
- 留言被集团采用才计分，未采用不发分；
- 留言优先投到「站段/单位/集团/部门/车间」栏目，不计入每日 40 分目标；
- 作息 08:00–23:05，非活跃时段低频唤醒；
- 令牌每 6 小时用 `/code/check` 自动续期，授权一次长期有效。

## 八、做成独立 App（APK）

`android/` 是一套可直接出 APK 的工程：Chaquopy 把 Python 服务打进应用，
前台服务保活，WebView 全屏加载本机页面。装好后点图标即用，不依赖 DSH、
Termux 或浏览器地址栏。

构建方式见 `android/README.md`：GitHub Actions 自动构建（推荐）、
手机 AndroidIDE 构建，或本地 `gradle assembleDebug`。

### GitHub Actions 云端构建（无需电脑、无需装 IDE）

仓库已带 `.github/workflows/android.yml`，含 JDK 17、Android SDK 34 与 Gradle 8.7 配置。

1. GitHub 新建仓库（Public / Private 都行，Actions 免费额度足够）。
2. 上传本项目，确保仓库根能看到 `.github/workflows/android.yml`、`android/`、`app/`、`web/`。
3. 进入 **Actions** → 左侧 **Build APK** → 右侧 **Run workflow**（push 也会自动触发）。
4. 运行结束后，在该次运行页面底部 **Artifacts** 下载 `gt-integral-apk`。
5. 解压得到 `app-debug.apk`，传到手机安装（允许“安装未知应用”）。

首次约 10–20 分钟（要下载 Chaquopy 的 Python 发行版与 SDK），之后有缓存更快。
构建失败时，Actions 日志里 `Build debug APK` 那一步的结尾就是具体原因。
