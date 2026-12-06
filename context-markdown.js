"use strict";

const markdownQuote = /^ {0,3}>[ \t]?/;
const markdownListItem = /^( *)([-+*]|\d{1,9}[.)])([ \t]+)(.*)$/;
const markdownSpeaker = /^\*\*([^*]+)：\*\*[ \t]*(（[^）]*）)?[ \t]*$/;

function appendMarkdownInline(parent, text) {
  const tokens = /(`+)([^`\n]+)\1(?!`)|\*\*([^*\n]+)\*\*|__([^_\n]+)__|\[([^\[\]\n]+)\]\((<[^<>\n]+>|[^()\s]*(?:\([^()\s]*\)[^()\s]*)*)\)/g;
  let offset = 0;
  for (const token of text.matchAll(tokens)) {
    parent.append(text.slice(offset, token.index));
    offset = token.index + token[0].length;
    const [, ticks, code, bold, underscores, label, destination] = token;
    if (ticks) {
      parent.append(element("code", code));
    } else if (bold || underscores) {
      parent.append(element("strong", bold ?? underscores));
    } else {
      const href = destination.startsWith("<") ? destination.slice(1, -1) : destination;
      const url = markdownLink(href);
      if (!url) {
        parent.append(token[0]);
        continue;
      }
      const link = element("a", label);
      link.href = url.href;
      link.rel = "noopener noreferrer";
      link.target = "_blank";
      parent.append(link);
    }
  }
  parent.append(text.slice(offset));
}

function markdownLink(href) {
  if (!/^(?:https?|obsidian):/i.test(href) || /[\s\x00-\x1f\x7f\\]/.test(href)) return null;
  try {
    return new URL(href);
  } catch {
    return null;
  }
}

function appendMarkdownList(parent, lines, index, depth) {
  const [, spaces, marker] = lines[index].match(markdownListItem);
  const ordered = /^\d/.test(marker);
  const list = element(ordered ? "ol" : "ul", "");
  if (ordered) list.start = parseInt(marker, 10);
  parent.append(list);
  while (index < lines.length) {
    const item = lines[index].match(markdownListItem);
    if (!item || item[1].length !== spaces.length || /^\d/.test(item[2]) !== ordered) break;
    const indent = item[1].length + item[2].length + item[3].length;
    const content = [item[4]];
    index++;
    while (index < lines.length) {
      const line = lines[index];
      if (!line.trim()) {
        content.push("");
      } else if (line.startsWith(" ".repeat(indent))) {
        content.push(line.slice(indent));
      } else {
        break;
      }
      index++;
    }
    const entry = element("li", "");
    appendMarkdownBlocks(entry, content, depth + 1);
    list.append(entry);
  }
  return index;
}

function appendMarkdownBlocks(parent, lines, depth = 0) {
  // All source text goes through DOM text nodes, including literal HTML and code.
  if (depth >= 12) {
    parent.append(element("p", lines.join("\n")));
    return;
  }
  let container = parent;
  let paragraph = [];
  function flushParagraph() {
    if (!paragraph.length) return;
    const node = element("p", "");
    appendMarkdownInline(node, paragraph.join("\n"));
    container.append(node);
    paragraph = [];
  }
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    const fence = line.match(/^ {0,3}(`{3,}|~{3,}).*$/);
    const heading = line.match(/^ {0,3}(#{1,6})[ \t]+(.*)$/);
    const speaker = depth === 0 && line.match(markdownSpeaker);
    const quote = markdownQuote.test(line);
    const list = markdownListItem.test(line);
    if (line.trim() && !(fence || heading || speaker || quote || list)) {
      paragraph.push(line);
      index++;
      continue;
    }

    flushParagraph();
    if (fence) {
      const [marker] = fence[1];
      const end = new RegExp(`^ {0,3}${marker}{${fence[1].length},}[ \\t]*$`);
      const start = index + 1;
      let boundary = start;
      while (boundary < lines.length && !end.test(lines[boundary])) boundary++;
      const closed = boundary < lines.length;
      if (!closed && depth === 0) {
        // A clipped transcript can lose its closing fence before the summary.
        boundary = start;
        while (boundary < lines.length && !/^##[ \t]+结论[ \t]*$/.test(lines[boundary])) boundary++;
      }
      const pre = element("pre", "");
      pre.append(element("code", lines.slice(start, boundary).join("\n")));
      container.append(pre);
      index = closed ? boundary + 1 : boundary;
      continue;
    } else if (heading) {
      container = parent;
      const title = element(`h${Math.min(heading[1].length + 2, 6)}`, "");
      appendMarkdownInline(title, heading[2]);
      parent.append(title);
    } else if (speaker) {
      const name = speaker[1];
      const kind = name === "用户" ? "user" : name.includes("bot 间传话") ? "relay" : "bot";
      container = element("div", "", "context-turn");
      container.dataset.speaker = kind;
      const byline = element("p", "", "context-byline");
      byline.append(element("strong", `${name}：`));
      if (speaker[2]) byline.append(element("span", speaker[2]));
      container.append(byline);
      parent.append(container);
    } else if (quote) {
      const content = [];
      while (index < lines.length && markdownQuote.test(lines[index])) {
        content.push(lines[index++].replace(markdownQuote, ""));
      }
      const block = element("blockquote", "");
      appendMarkdownBlocks(block, content, depth + 1);
      container.append(block);
      continue;
    } else if (list) {
      index = appendMarkdownList(container, lines, index, depth);
      continue;
    }
    index++;
  }
  flushParagraph();
}

function renderContextMarkdown(markdown) {
  const fragment = document.createDocumentFragment();
  appendMarkdownBlocks(fragment, markdown.split(/\r\n?|\n/));
  return fragment;
}
