"use strict";

const search = document.querySelector("#search");
const bot = document.querySelector("#bot");
const status = document.querySelector("#status");
const summary = document.querySelector("#summary");
const resultCount = document.querySelector("#result-count");
const feedback = document.querySelector("#feedback");
const retry = document.querySelector("#retry");
const list = document.querySelector("#items");
const contextPanel = document.querySelector("#context-panel");
const contextTitle = document.querySelector("#context-title");
const contextMetadata = document.querySelector("#context-metadata");
const contextChat = document.querySelector("#context-chat");
const contextSource = document.querySelector("#context-source");
const contextMessage = document.querySelector("#context-message");
const contextContent = document.querySelector("#context-content");
const contextScroll = document.querySelector("#context-scroll");

const pending = new Set();
let items = [];
let statuses = [];
let botIds = new Map();
let contextRequest;

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function announce(message, isError = false) {
  feedback.value = message;
  feedback.toggleAttribute("data-error", isError);
}

async function request(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error), { item: data.item, status: response.status });
  return data;
}

function replaceItem(item) {
  items = items.map((entry) => entry.id === item.id ? item : entry);
  if (contextPanel.open && contextPanel.dataset.id === item.id) {
    renderContextMetadata(item);
  }
}

function metadataNodes(item) {
  const date = element("time", item.date);
  date.dateTime = item.date;
  return [date, element("span", item.bot), element("span", item.status, "badge")];
}

function renderContextMetadata(item) {
  contextMetadata.replaceChildren(...metadataNodes(item));
  contextChat.replaceChildren();

  const id = item.bot && botIds.get(item.bot);
  if (typeof id !== "string" || !id.trim()) return;

  const link = element("a", `打开 ${item.bot} 对话`, "context-chat-link");
  link.href = `grokbot://app/v1/agent?id=${encodeURIComponent(id)}`;
  const hint = element("small", `跳到 bot 聊天后按日期 ${item.date} 往上翻`);
  hint.id = "context-chat-hint";
  link.setAttribute("aria-describedby", hint.id);
  contextChat.append(link, hint);
}

async function openContext(item) {
  contextRequest?.abort();
  contextRequest = new AbortController();
  const { signal } = contextRequest;
  contextPanel.dataset.id = item.id;
  contextTitle.textContent = item.topic;
  renderContextMetadata(item);
  contextSource.hidden = true;
  contextContent.replaceChildren();
  contextMessage.textContent = "正在读取上下文…";
  contextPanel.showModal();
  contextScroll.scrollTop = 0;

  try {
    const data = await request(`/api/context/${encodeURIComponent(item.id)}`, { signal });
    if (signal.aborted || !contextPanel.open) return;
    const source = [data.match, data.extracted && `提取于 ${data.extracted}`].filter(Boolean);
    contextSource.textContent = source.join(" · ");
    contextSource.hidden = !source.length;
    contextContent.replaceChildren(renderContextMarkdown(data.markdown));
    contextMessage.textContent = "";
  } catch (error) {
    if (signal.aborted || !contextPanel.open) return;
    contextMessage.textContent = error.status === 404 ? "暂无上下文" : "读取上下文失败，请关闭详情后重试。";
  }
}

function card(item) {
  const row = element("li", "", "item");
  row.dataset.id = item.id;
  row.dataset.status = item.status;
  const content = element("div", "");
  const metadata = element("div", "", "metadata");
  metadata.append(...metadataNodes(item));
  const heading = element("h2", "");
  const details = element("button", item.topic, "context-trigger");
  details.type = "button";
  details.setAttribute("aria-haspopup", "dialog");
  details.setAttribute("aria-controls", "context-panel");
  details.addEventListener("click", () => openContext(item));
  heading.append(details);
  content.append(metadata, heading, element("p", item.conclusion));

  const actions = element("div", "", "actions");
  const change = element("select", "");
  change.setAttribute("aria-label", `更改状态：${item.topic}`);
  for (const value of statuses) change.add(new Option(value, value));
  change.value = item.status;
  change.disabled = pending.has(item.id);
  change.addEventListener("change", () => saveStatus(item, change.value, actions, "select"));
  actions.append(change);
  if (item.status === "进行中" || item.status === "搁置") {
    const close = element("button", "关闭");
    close.type = "button";
    close.setAttribute("aria-label", `关闭：${item.topic}`);
    close.disabled = change.disabled;
    close.addEventListener("click", () => saveStatus(item, "已完成", actions, "button"));
    actions.append(close);
  }
  row.append(content, actions);
  return row;
}

function render() {
  const keyword = search.value.trim().toLocaleLowerCase();
  const filtered = items.filter((item) =>
    (!bot.value || item.bot === bot.value) &&
    (!status.value || item.status === status.value) &&
    `${item.topic} ${item.conclusion}`.toLocaleLowerCase().includes(keyword)
  );
  filtered.sort((a, b) => statuses.indexOf(a.status) - statuses.indexOf(b.status) ||
    b.date.localeCompare(a.date));

  const inProgress = items.filter((item) => item.status === "进行中").length;
  const onHold = items.filter((item) => item.status === "搁置").length;
  summary.textContent = `共 ${items.length} 条 · 进行中 ${inProgress} · 搁置 ${onHold}`;
  resultCount.textContent = filtered.length ? `显示 ${filtered.length} 条` : "没有符合条件的事项";
  list.replaceChildren(...filtered.map(card));
}

async function saveStatus(item, nextStatus, actions, control) {
  if (nextStatus === item.status || pending.has(item.id)) return;
  const hadFocus = actions.contains(document.activeElement);
  pending.add(item.id);
  for (const input of actions.children) input.disabled = true;
  announce("正在保存…");
  try {
    const data = await request(`/api/items/${item.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: nextStatus, previousStatus: item.status }),
    });
    replaceItem(data.item);
    announce(`已保存 · ${data.item.status}`);
  } catch (error) {
    if (error.item) replaceItem(error.item);
    announce(error.item ? error.message : "未能确认保存，请重试或刷新核对。", true);
  } finally {
    const restoreFocus = hadFocus &&
      (document.activeElement === document.body || actions.contains(document.activeElement));
    pending.delete(item.id);
    render();
    if (restoreFocus) {
      const replacement = Array.from(list.children).find((row) => row.dataset.id === item.id);
      (replacement?.querySelector(control) ?? replacement?.querySelector("select") ??
        resultCount).focus({ preventScroll: true });
    }
  }
}

async function load() {
  retry.hidden = true;
  announce("正在读取事项…");
  try {
    const data = await request("/api/items");
    ({ items, statuses } = data);
    botIds = new Map(Object.entries(data.botIds ?? {}));
    for (const name of Array.from(new Set(items.map((item) => item.bot))).sort((a, b) => a.localeCompare(b, "zh-CN"))) {
      bot.add(new Option(name, name));
    }
    for (const value of statuses) status.add(new Option(value, value));
    render();
    announce("");
  } catch {
    announce("读取失败，请确认 Mac mini 的服务正在运行。", true);
    retry.hidden = false;
  }
}

for (const filter of [search, bot, status]) filter.addEventListener("input", render);
retry.addEventListener("click", load);
document.querySelector("#context-close").addEventListener("click", () => contextPanel.close());
contextPanel.addEventListener("close", () => {
  if (contextPanel.open) return;
  contextRequest?.abort();
  const row = Array.from(list.children).find((entry) => entry.dataset.id === contextPanel.dataset.id);
  (row?.querySelector(".context-trigger") ?? resultCount).focus({ preventScroll: true });
});
load();
