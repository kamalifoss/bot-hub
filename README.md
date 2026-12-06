# Bot 中台 (Bot Hub)

## English

Search and filter tasks collected from multiple bots, update status, and read the Markdown context for each item. A local JSON file persists the data and the app regenerates a Markdown summary after successful changes.

**Screenshot placeholder** · A fictional task list with the context drawer open.

Requires Python 3.9 or newer on macOS or Linux. To load fictional tasks and open the local service:

```sh
python3 server.py init --sample
python3 server.py serve
```

Open `http://127.0.0.1:8776`. Run `python3 server.py init` in a fresh data directory for an empty list. To update by file, run `python3 server.py apply changes.json`. The update file can contain `items`, `removeIds` and an ISO date with offset in `reviewedAt`. An item can include `contextMarkdown` and optionally `overwriteContext`. Use `python3 server.py render` for a fresh Markdown summary.

| Environment variable | Purpose |
| --- | --- |
| `BOT_HUB_DATA_DIR` | Runtime JSON, contexts and `index.md`. Defaults to project `data/`. |
| `BOT_HUB_HOST` | Listening IPv4 address, default `127.0.0.1`. |
| `BOT_HUB_PORT` | Default `8776`. |
| `BOT_HUB_ALLOWED_CIDR` | Optional IPv4 client network filter. |
| `BOT_HUB_PYTHON` | Interpreter used by the optional macOS launcher. |

On macOS, run `bash launch-macos.sh install` after initialization to render and install the LaunchAgent. Use `open`, `ensure` or `stop` for day-to-day operation. A non-loopback address exposes task data to clients allowed by your network and optional CIDR setting. The service has no account sign-in.

AI agents helped build the item schema, context viewer and synchronized changes between the browser, CLI and Markdown summary.

## 中文

把多个 Bot 的事项集中到一个本地页面，支持搜索、筛选、改状态和查看 Markdown 上下文。更新会保存到本地 JSON，并重新生成 Markdown 摘要。

**截图占位** · 虚构事项的筛选列表和详情栏。

使用 Python 3.9 或更新版本。运行 `python3 server.py init --sample` 导入虚构示例，或用 `init` 创建空数据。运行 `python3 server.py serve` 后访问 `http://127.0.0.1:8776`。命令 `apply` 可接收 JSON 增量，`render` 可重建 `index.md`。

`BOT_HUB_DATA_DIR` 自定义数据目录，`BOT_HUB_HOST` 和 `BOT_HUB_PORT` 指定监听地址和端口，`BOT_HUB_ALLOWED_CIDR` 可限制客户端网段。初始化后可在 macOS 用 `bash launch-macos.sh install` 安装登录启动项。服务没有登录界面，非本机监听时请通过网络访问控制保护数据。

AI 智能体协助搭建了事项结构、上下文查看器和网页、命令行、Markdown 摘要间的更新流程。
