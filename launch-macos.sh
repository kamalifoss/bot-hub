#!/bin/bash
set -eu
umask 077

app_dir=$(cd -- "$(/usr/bin/dirname "$0")" && /bin/pwd -P)
label="local.kamalifoss.bot-hub"
domain="gui/$(/usr/bin/id -u)"
job="$domain/$label"
installed_plist="$HOME/Library/LaunchAgents/$label.plist"

fail() { printf '%s\n' "$*" >&2; exit 1; }
loaded() { /bin/launchctl print "$job" >/dev/null 2>&1; }
stop() {
    if loaded; then
        /bin/launchctl bootout "$job" || ! loaded || fail "无法停止 Bot 中台。"
    fi
}

ensure_running() {
    [[ -r $installed_plist ]] || fail '请先运行 launch-macos.sh install。'
    local host port url response deadline
    host=$(/usr/libexec/PlistBuddy -c 'Print :EnvironmentVariables:BOT_HUB_HOST' "$installed_plist")
    port=$(/usr/libexec/PlistBuddy -c 'Print :EnvironmentVariables:BOT_HUB_PORT' "$installed_plist")
    url="http://$host:$port"
    loaded || /bin/launchctl bootstrap "$domain" "$installed_plist" >&2
    deadline=$((SECONDS + 8))
    while true; do
        response=$(/usr/bin/curl -q --noproxy '*' -fsS --max-time 1 "$url/healthz" 2>/dev/null) || response=''
        if [[ $response == '{"service":"bot-hub","status":"ok"}' ]]; then
            printf '%s\n' "$url/"
            return
        fi
        (( SECONDS < deadline )) || fail "Bot 中台未通过健康检查，请检查数据初始化和 LaunchAgent 日志。"
        /bin/sleep 0.25
    done
}

case "${1:-open}" in
    open)
        url=$(ensure_running)
        /usr/bin/open "$url" || fail "请在浏览器中打开 $url"
        ;;
    ensure)
        ensure_running
        ;;
    install)
        python_bin=$(command -v "${BOT_HUB_PYTHON:-python3}") || fail '请先安装 Python 3.9 或更新版本。'
        "$python_bin" - "$app_dir" "$installed_plist" <<'PYTHON'
import ipaddress
import os
from pathlib import Path
import plistlib
import sys
import tempfile

project = Path(sys.argv[1])
target = Path(sys.argv[2])
data = Path(os.environ.get("BOT_HUB_DATA_DIR") or project / "data").expanduser().resolve()
if not (data / "items.json").is_file():
    raise SystemExit("请先运行 python3 server.py init 或 init --sample。")
host = ipaddress.IPv4Address(os.environ.get("BOT_HUB_HOST") or "127.0.0.1")
port = int(os.environ.get("BOT_HUB_PORT") or "8776")
if host.is_unspecified or not 1 <= port <= 65535:
    raise SystemExit("请配置具体的 IPv4 地址与有效端口。")
profile = plistlib.loads((project / "local.bot-hub.plist").read_bytes())
profile["ProgramArguments"][0] = sys.executable
profile["ProgramArguments"][2] = str(project / "server.py")
profile["WorkingDirectory"] = str(project)
profile["StandardErrorPath"] = str(data / "logs/server.log")
profile["EnvironmentVariables"].update(BOT_HUB_HOST=str(host), BOT_HUB_PORT=str(port), BOT_HUB_DATA_DIR=str(data))
if os.environ.get("BOT_HUB_ALLOWED_CIDR"):
    profile["EnvironmentVariables"]["BOT_HUB_ALLOWED_CIDR"] = str(
        ipaddress.IPv4Network(os.environ["BOT_HUB_ALLOWED_CIDR"], strict=False))
(data / "logs").mkdir(exist_ok=True)
target.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
    stream.write(plistlib.dumps(profile))
    temporary = Path(stream.name)
try:
    temporary.replace(target)
finally:
    temporary.unlink(missing_ok=True)
PYTHON
        stop
        ensure_running
        ;;
    stop)
        stop
        ;;
    *)
        fail '用法为 launch-macos.sh [open|ensure|install|stop]'
        ;;
esac
