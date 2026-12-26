// Markdown básico (títulos, listas, código, negrita) convertido en nodos del DOM.
// Al no usar innerHTML, una respuesta del modelo no puede inyectar HTML.
import { el } from "./dom.js";

function inline(text) {
  return text.split(/(`[^`\n]+`|\*\*[^*]+\*\*)/).filter(Boolean).map((part) => {
    if (/^`[^`]+`$/.test(part)) return el("code", {}, part.slice(1, -1));
    if (/^\*\*[^*]+\*\*$/.test(part)) return el("strong", {}, part.slice(2, -2));
    return part;
  });
}

const BULLET = /^\s*[-*]\s+/;
const NUMBER = /^\s*(\d+)[.)]\s+/;
const HEADING = /^#{1,6}\s+/;
const FENCE = /^\s*```/;

export function renderMarkdown(text) {
  const out = document.createDocumentFragment();
  const lines = text.split("\n");
  let i = 0;

  const list = (tag, pattern) => {
    const node = el(tag);
    if (tag === "ol") node.start = Number(lines[i].match(NUMBER)[1]);
    while (i < lines.length && pattern.test(lines[i])) {
      node.append(el("li", {}, ...inline(lines[i++].replace(pattern, ""))));
    }
    out.append(node);
  };

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
    } else if (FENCE.test(line)) {
      const code = [];
      i++;
      while (i < lines.length && !FENCE.test(lines[i])) code.push(lines[i++]);
      i++;
      out.append(el("pre", { tabIndex: 0 }, el("code", {}, code.join("\n"))));
    } else if (HEADING.test(line)) {
      out.append(el("h3", {}, ...inline(line.replace(HEADING, ""))));
      i++;
    } else if (BULLET.test(line)) {
      list("ul", BULLET);
    } else if (NUMBER.test(line)) {
      list("ol", NUMBER);
    } else {
      const paragraph = el("p");
      while (i < lines.length && lines[i].trim()
        && ![FENCE, HEADING, BULLET, NUMBER].some((pattern) => pattern.test(lines[i]))) {
        if (paragraph.hasChildNodes()) paragraph.append(el("br"));
        paragraph.append(...inline(lines[i++]));
      }
      out.append(paragraph);
    }
  }
  return out;
}
