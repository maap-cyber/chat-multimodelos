// Crea un elemento. El texto entra siempre como texto, nunca como HTML.
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  const { style, attrs, ...rest } = props;
  Object.assign(node, rest);
  for (const [name, value] of Object.entries(style ?? {})) node.style.setProperty(name, value);
  for (const [name, value] of Object.entries(attrs ?? {})) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

export const $ = (id) => document.getElementById(id);
