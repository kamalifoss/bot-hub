#!/usr/bin/env python3
import argparse
import fcntl
import ipaddress
import json
import os
import re
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("BOT_HUB_DATA_DIR") or ROOT / "data").expanduser().resolve()
DATA = DATA_DIR / "items.json"
INDEX = DATA_DIR / "index.md"
CONTEXTS = DATA_DIR / "contexts"
CONTEXT_PREFIX = "/api/context/"
CONTEXT_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
HOST = ipaddress.IPv4Address(os.environ.get("BOT_HUB_HOST") or "127.0.0.1")
PORT = int(os.environ.get("BOT_HUB_PORT") or "8776")
ALLOWED_CIDR = os.environ.get("BOT_HUB_ALLOWED_CIDR")
LOCAL_URL = f"http://{HOST}:{PORT}"
TZ = ZoneInfo("Asia/Shanghai")
STATES = ("进行中", "搁置", "待办", "例行", "已完成")
ENTRY_FIELDS = ("date", "bot", "topic", "conclusion", "status")
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/context-markdown.js": ("context-markdown.js", "text/javascript; charset=utf-8"),
}


def now():
    return datetime.now(TZ).isoformat(timespec="seconds")


@contextmanager
def index_lock():
    # Lock the directory itself, which keeps its inode when JSON is replaced.
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(DATA_DIR, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def parse_timestamp(text):
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("时间需包含时区，例如 +08:00")
    return value


def validate_items(items):
    ids = set()
    for item in items:
        if not all(isinstance(item.get(field), str) for field in ENTRY_FIELDS):
            raise ValueError("每条事项需要 date、bot、topic、conclusion 和 status 文本字段")
        if date.fromisoformat(item["date"]).isoformat() != item["date"]:
            raise ValueError("日期格式需为 YYYY-MM-DD")
        if not item["bot"].strip() or not item["topic"].strip():
            raise ValueError("bot 和话题不能为空")
        if str(UUID(item["id"])) != item["id"] or item["id"] in ids:
            raise ValueError("事项 ID 无效或重复")
        ids.add(item["id"])
        if item["status"] not in STATES:
            raise ValueError("事项状态无效")
        if item.get("manuallyClosed") and item["status"] != "已完成":
            raise ValueError("手动关闭的事项只能由网页手动重开")


def read_index():
    if not DATA.is_file():
        raise FileNotFoundError("请先运行 python3 server.py init 或 init --sample。")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    validate_items(data["items"])
    return data


def context_path(item_id):
    if not CONTEXT_ID.fullmatch(item_id):
        raise ValueError("事项 ID 无效")
    path = CONTEXTS / f"{item_id}.md"
    # Require the actual file path, including its directory, to be unredirected.
    if path.resolve() != path:
        raise ValueError("上下文路径无效")
    return path


def context_content(raw):
    frontmatter = re.match(r"\A---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)", raw, re.M | re.S)
    result = {"markdown": raw}
    if frontmatter:
        result["markdown"] = raw[frontmatter.end():]
        for line in frontmatter[1].splitlines():
            key, separator, value = line.partition(":")
            if separator and key in ("match", "extracted"):
                result[key] = value.strip()
    return result


def markdown(data):
    items = sorted(data["items"], key=lambda item: item["date"], reverse=True)
    counts = Counter(item["status"] for item in items)
    bots = Counter(item["bot"] for item in items)
    updated = parse_timestamp(data["updatedAt"]).astimezone(TZ).strftime("%Y-%m-%d %H:%M")
    first = items[-1]["date"] if items else ""
    last = items[0]["date"] if items else ""
    lines = [
        "---",
        "title: Bot 中台",
        f"updated: {updated}",
        f"last_reviewed: {data['lastReviewedAt']}",
        "timezone: Asia/Shanghai",
        "type: bot-hub",
        f"item_count: {len(items)}",
        f"date_from: {first}",
        f"date_to: {last}",
        "---",
        "",
        "# Bot 中台",
        "",
        "<!-- 由 items.json 自动生成。 -->",
        "",
        f"> 浏览器可编辑页 [{LOCAL_URL}/]({LOCAL_URL}/)。",
        "> 网页可搜索、筛选和修改状态，保存后会更新此摘要。",
        "",
        "## 元信息",
        "",
        f"- 更新时间（Asia/Shanghai） {updated}",
        f"- 条数 {len(items)}",
        f"- 时间跨度 {first} → {last}",
        f"- 覆盖 bot {'、'.join(data['botIds'])}",
        f"- 收录范围 {data['coverageNote']}",
        "",
        "## 按状态统计",
        "",
        *(f"- {state}：{counts[state]}" for state in ("已完成", "进行中", "待办", "例行", "搁置")),
        "",
        "## 按 Bot 统计",
        "",
        *(f"- {bot}：{count}" for bot, count in bots.most_common()),
        "",
        "## 每日增量怎么做",
        "",
        "1. 以数据目录的 `items.json` 为准，沿用已有条目的 `id`。",
        "2. 运行 `python3 server.py apply /path/to/changes.json` 写入增量。",
        "   可提供 `items`、`removeIds` 和带时区的 `reviewedAt`。新增条目提供 date、bot、topic、conclusion 和 status。",
        "   `contextMarkdown` 可写入上下文，`overwriteContext: true` 可替换已有文本。",
        "3. 网页手动关闭的条目保持已完成状态，可在网页重开。运行 `python3 server.py render` 重建摘要。",
        "",
        "## Bot id 速查",
        "",
        "| Bot | id |",
        "| --- | --- |",
        *(f"| {bot} | `{id_}` |" for bot, id_ in data["botIds"].items()),
        "",
        "## 需关注（进行中 / 搁置）",
    ]

    def entry(item):
        fields = [item[key].replace("|", r"\|").replace("\n", "<br>") for key in ENTRY_FIELDS]
        return "- " + " | ".join(fields)

    for state in ("进行中", "搁置"):
        matches = [entry(item) for item in items if item["status"] == state]
        lines.extend(["", f"### {state}", "", *(matches or ["无"])])
    lines.extend(["", "## 事项列表", "", *(entry(item) for item in items), ""])
    return "\n".join(lines)


def stage_file(destination, contents):
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=f".{destination.name}.",
                                     delete=False, mode="w", encoding="utf-8", newline="") as stream:
        path = Path(stream.name)
        try:
            mode = destination.stat().st_mode & 0o777 if destination.exists() else 0o600
            os.fchmod(stream.fileno(), mode)
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    return path


def render_index(data):
    contents = markdown(data)
    if not INDEX.exists() or INDEX.read_text(encoding="utf-8") != contents:
        stage_file(INDEX, contents).replace(INDEX)


def commit(data, context_updates=None):
    validate_items(data["items"])
    previous_json = DATA.read_text(encoding="utf-8")
    replacements = {}
    backups = {}
    published = []
    try:
        for item_id, (contents, overwrite) in (context_updates or {}).items():
            CONTEXTS.mkdir(exist_ok=True)
            destination = context_path(item_id)
            if destination.exists():
                if not overwrite:
                    continue
                backups[destination] = stage_file(destination, destination.read_bytes().decode("utf-8"))
            replacements[destination] = stage_file(destination, contents)
        context_files = tuple(replacements)
        replacements[DATA] = stage_file(DATA, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        replacements[INDEX] = stage_file(INDEX, markdown(data))
        for destination in context_files:
            staged = replacements[destination]
            if destination in backups:
                staged.replace(destination)
            else:
                try:
                    os.link(staged, destination)
                except FileExistsError:
                    continue
            published.append(destination)
        replacements[DATA].replace(DATA)
        try:
            replacements[INDEX].replace(INDEX)
        except OSError:
            stage_file(DATA, previous_json).replace(DATA)
            raise
    except OSError:
        for destination in reversed(published):
            if destination in backups:
                backups[destination].replace(destination)
            else:
                destination.unlink(missing_ok=True)
        raise
    finally:
        for staged in (*replacements.values(), *backups.values()):
            staged.unlink(missing_ok=True)


def apply_changes(path):
    changes = json.loads(path.read_text(encoding="utf-8"))
    with index_lock():
        data = read_index()
        items = {item["id"]: item for item in data["items"]}
        removes = set(changes.get("removeIds", []))
        context_updates = {}
        for patch in changes.get("items", []):
            unknown = patch.keys() - {*ENTRY_FIELDS, "id", "contextMarkdown", "overwriteContext"}
            if unknown:
                raise ValueError(f"无法识别的增量字段 {', '.join(sorted(unknown))}")
            if "id" in patch:
                previous = items[patch["id"]]
            else:
                identity = tuple(patch[field] for field in ("date", "bot", "topic"))
                previous = next((item for item in items.values() if identity ==
                                 (item["date"], item["bot"], item["topic"])), {"id": str(uuid4())})
            item = {**previous, **{key: patch[key] for key in ENTRY_FIELDS if key in patch}}
            if previous.get("manuallyClosed"):
                item["status"] = "已完成"
            items[item["id"]] = item
            overwrite = patch.get("overwriteContext", False)
            if type(overwrite) is not bool or (overwrite and "contextMarkdown" not in patch):
                raise ValueError("overwriteContext 需要布尔值，且替换时需提供 contextMarkdown")
            if "contextMarkdown" in patch:
                contents = patch["contextMarkdown"]
                if not isinstance(contents, str):
                    raise ValueError("contextMarkdown 需为 Markdown 文本")
                if item["id"] not in removes:
                    context_updates[item["id"]] = (contents, overwrite)
        data["items"] = [item for item in items.values() if item["id"] not in removes]
        if "reviewedAt" in changes:
            reviewed = parse_timestamp(changes["reviewedAt"])
            if reviewed > parse_timestamp(data["lastReviewedAt"]):
                data["lastReviewedAt"] = reviewed.astimezone(TZ).isoformat(timespec="seconds")
        data["updatedAt"] = now()
        commit(data, context_updates)


class IndexServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, address):
        self.peer_range = ipaddress.IPv4Network(ALLOWED_CIDR, strict=False) if ALLOWED_CIDR else None
        super().__init__(address)
        host, port = self.server_address
        self.expected_hosts = {f"{host}:{port}"}
        if host == "127.0.0.1":
            self.expected_hosts.add(f"localhost:{port}")

    def verify_request(self, request, address):
        peer = ipaddress.IPv4Address(address[0])
        if self.peer_range is not None:
            return peer in self.peer_range
        return peer.is_loopback if HOST.is_loopback else True


class IndexHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, format, *args):
        return

    def send_content(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send_content(status, "application/json; charset=utf-8",
                          json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def valid_host(self):
        hosts = self.headers.get_all("Host") or []
        if len(hosts) == 1 and hosts[0] in self.server.expected_hosts:
            return True
        self.send_json(403, {"error": "请使用配置的 Bot 中台地址。"})
        return False

    def get_context(self, item_id):
        if not CONTEXT_ID.fullmatch(item_id):
            self.send_json(404, {"error": "暂无上下文"})
            return
        try:
            with index_lock():
                data = read_index()
                if not any(item["id"] == item_id for item in data["items"]):
                    raise FileNotFoundError
                try:
                    path = context_path(item_id)
                except (ValueError, RuntimeError):
                    raise FileNotFoundError from None
                if not path.is_file():
                    raise FileNotFoundError
                contents = path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            self.send_json(404, {"error": "暂无上下文"})
        except (OSError, ValueError, KeyError, TypeError):
            self.send_json(500, {"error": "无法读取上下文。"})
        else:
            self.send_json(200, context_content(contents))

    def do_GET(self):
        if not self.valid_host():
            return
        if self.path == "/healthz":
            self.send_json(200, {"service": "bot-hub", "status": "ok"})
        elif self.path == "/api/items":
            try:
                with index_lock():
                    data = read_index()
            except (OSError, ValueError, KeyError, TypeError):
                self.send_json(500, {"error": "无法读取 Bot 中台数据。"})
                return
            self.send_json(200, {"items": data["items"], "statuses": STATES,
                                 "botIds": data.get("botIds", {})})
        elif self.path.startswith(CONTEXT_PREFIX):
            self.get_context(self.path[len(CONTEXT_PREFIX):])
        elif self.path in STATIC:
            name, content_type = STATIC[self.path]
            self.send_content(200, content_type, (ROOT / name).read_bytes())
        else:
            self.send_json(404, {"error": "页面不存在。"})

    def do_PATCH(self):
        if not self.valid_host():
            return
        if (self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}") or
                self.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
            self.send_json(403, {"error": "请在 Bot 中台页面内保存。"})
            return
        prefix = "/api/items/"
        if not self.path.startswith(prefix):
            self.send_json(404, {"error": "事项不存在。"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= 1024:
                raise ValueError
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            previous, target = body["previousStatus"], body["status"]
            if previous not in STATES or target not in STATES:
                raise ValueError
        except (ValueError, TypeError, KeyError):
            self.send_json(400, {"error": "状态请求无效。"})
            return
        try:
            with index_lock():
                data = read_index()
                item = next((entry for entry in data["items"] if entry["id"] == self.path[len(prefix):]), None)
                if item is None:
                    status, result = 404, {"error": "事项不存在。"}
                elif item["status"] == target:
                    render_index(data)
                    status, result = 200, {"item": item}
                elif item["status"] != previous:
                    status, result = 409, {"error": "状态已在别处更新，请核对后再改。", "item": item}
                else:
                    item["status"] = target
                    if target == "已完成":
                        item["manuallyClosed"] = True
                    else:
                        item.pop("manuallyClosed", None)
                    data["updatedAt"] = now()
                    commit(data)
                    status, result = 200, {"item": item}
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"保存索引失败 {type(error).__name__}", file=sys.stderr)
            self.send_json(500, {"error": "写入索引失败，请重试。"})
            return
        self.send_json(status, result)


def initialize(sample=False):
    with index_lock():
        if DATA.exists():
            raise FileExistsError("数据已存在，初始化已停止。")
        data = {"items": [], "botIds": {}, "coverageNote": "", "updatedAt": now(), "lastReviewedAt": now()}
        if sample:
            examples = ROOT / "examples"
            data = json.loads((examples / "items.sample.json").read_text(encoding="utf-8"))
            validate_items(data["items"])
            CONTEXTS.mkdir(exist_ok=True)
            context = context_path(data["items"][0]["id"])
            if context.exists():
                raise FileExistsError("示例上下文的目标文件已存在。")
            contents = (examples / "context.sample.md").read_text(encoding="utf-8")
            staged_context = stage_file(context, contents)
            try:
                os.link(staged_context, context)
            finally:
                staged_context.unlink(missing_ok=True)
            try:
                stage_file(DATA, json.dumps(data, ensure_ascii=False, indent=2) + "\n").replace(DATA)
            except OSError:
                context.unlink(missing_ok=True)
                raise
        else:
            stage_file(DATA, json.dumps(data, ensure_ascii=False, indent=2) + "\n").replace(DATA)
        render_index(data)


def serve():
    if HOST.is_unspecified:
        raise ValueError("BOT_HUB_HOST 需要具体的 IPv4 地址。")
    with index_lock():
        render_index(read_index())
    with IndexServer((str(HOST), PORT)) as server:
        print(f"Bot 中台 · {LOCAL_URL}/", flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Bot 中台")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    commands.add_parser("render")
    init = commands.add_parser("init")
    init.add_argument("--sample", action="store_true", help="载入虚构示例")
    apply = commands.add_parser("apply")
    apply.add_argument("changes", type=Path)
    args = parser.parse_args()
    if args.command == "serve":
        serve()
    elif args.command == "init":
        initialize(args.sample)
    elif args.command == "apply":
        apply_changes(args.changes)
    else:
        with index_lock():
            render_index(read_index())


if __name__ == "__main__":
    main()
