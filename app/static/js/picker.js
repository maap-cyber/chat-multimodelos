// Selector de modelo del cuadro de mensaje.
import { $, el } from "./dom.js";

export function createPicker({ getModels, getSelected, onSelect }) {
  const root = $("picker");
  const button = $("picker-button");
  const menu = $("picker-menu");
  const list = $("picker-list");
  let options = [];
  let focused = 0;

  function focus(index) {
    if (!options.length) return;
    focused = (index + options.length) % options.length;
    options.forEach((option, i) => option.classList.toggle("focused", i === focused));
    options[focused].scrollIntoView({ block: "nearest" });
    list.setAttribute("aria-activedescendant", options[focused].id);
  }

  function toggle(open) {
    menu.hidden = !open;
    button.setAttribute("aria-expanded", open);
    if (!open) return;
    list.focus();
    focus(Math.max(0, getModels().findIndex((m) => m.id === getSelected())));
  }

  function choose(index) {
    onSelect(getModels()[index].id);
    toggle(false);
    $("input").focus();
  }

  button.addEventListener("click", () => toggle(menu.hidden));
  list.addEventListener("keydown", (event) => {
    const actions = {
      ArrowDown: () => focus(focused + 1),
      ArrowUp: () => focus(focused - 1),
      Home: () => focus(0),
      End: () => focus(options.length - 1),
      Enter: () => choose(focused),
      " ": () => choose(focused),
    };
    if (!actions[event.key]) return;
    event.preventDefault();
    actions[event.key]();
  });
  menu.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    toggle(false);
    button.focus();
  });
  menu.addEventListener("click", (event) => {
    if (event.target.closest("[data-open-models]")) toggle(false);
  });
  document.addEventListener("pointerdown", (event) => {
    if (!menu.hidden && !root.contains(event.target)) toggle(false);
  });

  return function update() {
    const models = getModels();
    options = models.map((model, index) => {
      const option = el("li",
        {
          id: `model-option-${index}`,
          attrs: { role: "option", "aria-selected": model.id === getSelected() },
          style: { "--model": model.color },
        },
        el("span", { className: "swatch" }),
        el("div", {}, el("strong", {}, model.name), el("small", {}, model.vision ? `${model.provider}. Lee imágenes` : model.provider)));
      option.addEventListener("click", () => choose(index));
      option.addEventListener("pointermove", () => focus(index));
      return option;
    });
    list.replaceChildren(...options);
    list.hidden = !models.length;

    const model = models.find((m) => m.id === getSelected());
    root.style.setProperty("--model", model?.color ?? "var(--line)");
    $("picker-name").textContent = model?.name ?? "Sin modelos";
    button.setAttribute("aria-label", model ? `Modelo: ${model.name}` : "Añadir modelos");
  };
}
