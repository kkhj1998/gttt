#!/bin/sh
# 在 Termux 中运行：把本项目配置为独立运行的“积分手账”
# 用法：把 gt-integral 整个目录放到 Termux 的家目录，然后 sh ~/gt-integral/termux-setup.sh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
echo "项目目录：$DIR"

# 1) 依赖（Termux 官方源）
if ! command -v python3 >/dev/null 2>&1; then
  echo "安装 python…"
  pkg install -y python
fi
python3 -V

# 2) 首次启动，确认能跑
"$DIR/start.sh" || true

# 3) 开机自启（需要装 Termux:Boot 并打开一次）
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/10-gt-integral.sh" <<EOS
#!/bin/sh
termux-wake-lock 2>/dev/null || true
cd "$DIR" && ./start.sh >> data/gt.log 2>&1
EOS
chmod +x "$HOME/.termux/boot/10-gt-integral.sh"

# 4) 桌面小组件：一键启动 + 打开页面（需要装 Termux:Widget）
mkdir -p "$HOME/.shortcuts"
cat > "$HOME/.shortcuts/积分手账.sh" <<EOS
#!/bin/sh
cd "$DIR" && ./start.sh
am start -a android.intent.action.VIEW -d "http://127.0.0.1:8787" >/dev/null 2>&1 || true
EOS
chmod +x "$HOME/.shortcuts/积分手账.sh"

cat <<'MSG'

—— 还需要在手机上做三步 ——
1. 装 Termux:Boot 与 Termux:Widget（F-Droid 或应用商店），两个都先打开一次；
2. 桌面长按空白处 → 小组件 → Termux:Widget → 选「积分手账」；
3. 浏览器打开 http://127.0.0.1:8787 → 菜单 → 添加到主屏幕（得到全屏图标）。

日常：点小组件（自动拉起服务并打开页面），或直接点桌面图标。
MSG