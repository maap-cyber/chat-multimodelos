// Pantalla «Modelos»: claves de la nube y descargas locales.
import * as api from "./api.js";
import { $, el } from "./dom.js";

const POLL_MS = 1000;
const gb = (n) => `${n.toLocaleString("es", { maximumFractionDigits: 1 })} GB`;
const FIT = {
  bien: "Va bien en tu equipo",
  justo: "Irá justo de memoria",
  "no cabe": "No cabe en la memoria de tu equipo",
};

// Resume la ficha con los datos que haya.
function details(model) {
  const short = (n) => n.toLocaleString("es", { notation: "compact", maximumFractionDigits: 1 });
  const languages = model.languages ?? [];
  return [
    model.author && `De ${model.author}`,
    model.params && `parámetros: ${short(model.params)}`,
    model.context && `contexto de ${short(model.context)} tokens`,
    languages.length > 0 && (languages.length > 4 ? `${languages.length} idiomas` : `idiomas: ${languages.join(", ")}`),
    model.downloads != null && `${short(model.downloads)} descargas al mes`,
    model.likes != null && `${short(model.likes)} me gusta`,
    model.updated && `actualizado el ${new Date(model.updated).toLocaleDateString("es")}`,
  ].filter(Boolean).join(", ");
}

export function createModelsPanel({ onChange, onUse }) {
  const dialog = $("models");
  let local = null;
  let results = [];
  let ready = "";    // modelos locales listos, para avisar cuando termina una descarga
  let timer = 0;

  // Botón con espera y error. `done` recibe la respuesta de la acción.
  function action(label, run, { className = "secondary", done = () => {}, name = label } = {}) {
    const button = el("button", { type: "button", className, attrs: { "aria-label": name, "data-key": name } }, label);
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        done(await run());
      } catch (error) {
        alert(error.message);
      } finally {
        button.disabled = false;
      }
    });
    return button;
  }

  // Al repintar una lista, el foco del teclado vuelve al mismo botón.
  function replace(container, nodes) {
    const key = container.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    container.replaceChildren(...nodes);
    if (key) container.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus();
  }

  // ---------- Nube ----------

  function cloudCard(provider) {
    const card = el("article", { className: "cloud", style: { "--model": provider.color } });
    const update = (next) => { card.replaceWith(cloudCard(next)); onChange(); };
    const title = el("h4", {}, provider.name, " ", el("span", {}, `de ${provider.company}`));

    if (!provider.connected) {
      const id = `key-${provider.key}`;
      const input = el("input", {
        id, type: "password", required: true, autocomplete: "off", spellcheck: false,
        placeholder: "Pega aquí tu clave",
      });
      const submit = el("button", { type: "submit", className: "primary" }, "Conectar");
      const error = el("p", { className: "note error", attrs: { role: "alert" } });
      const form = el("form", { className: "key-form" },
        el("label", { htmlFor: id }, "Clave de API"), el("div", {}, input, submit), error,
        el("p", { className: "note" },
          "Se guarda solo en este equipo. ",
          el("a", { href: provider.key_url, target: "_blank", rel: "noopener" }, `Crear una clave en ${provider.company}`)));
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        error.textContent = "";
        submit.disabled = true;
        submit.textContent = "Comprobando…";
        try {
          update(await api.connectCloud(provider.key, input.value));
        } catch (problem) {
          error.textContent = problem.message;
          submit.disabled = false;
          submit.textContent = "Conectar";
        }
      });
      card.append(title, form);
      return card;
    }

    const source = provider.from_env ? "Clave tomada del archivo .env" : "Conectado";
    const boxes = provider.models.map((model) => {
      const box = el("input", { type: "checkbox", checked: model.visible, value: model.id });
      return el("label", {}, box, model.name);
    });
    const list = el("fieldset", { className: "checks" },
      el("legend", {}, "Modelos que aparecen en el selector"), ...boxes);
    list.addEventListener("change", async () => {
      const ids = [...list.querySelectorAll(":checked")].map((box) => box.value);
      try {
        await api.setVisible(provider.key, ids);
        onChange();
      } catch (error) {
        alert(error.message);
      }
    });
    card.append(
      el("div", { className: "cloud-head" }, title,
        el("p", { className: "note" }, provider.hint ? `${source}, termina en ${provider.hint}` : source),
        action("Actualizar lista", () => api.refreshCloud(provider.key),
          { done: update, name: `Actualizar lista de ${provider.name}` }),
        ...(provider.from_env ? [] : [action("Quitar clave", () => api.disconnectCloud(provider.key),
          { done: update, name: `Quitar clave de ${provider.company}` })])),
      boxes.length ? list : el("p", { className: "note" }, "Aún no hay modelos. Pulsa «Actualizar lista»."));
    return card;
  }

  // ---------- Local ----------

  const act = (run) => async () => { await run(); await refreshLocal(); };

  function localRow(model) {
    const { repo, name } = model;
    const total = model.size ?? model.gb * 1e9;
    const button = (label, run, options) => action(label, act(run), { name: `${label} ${name}`, ...options });
    const buttons = {
      available: () => [button("Descargar", () => api.downloadLocal(repo),
        { className: repo === local.recommended ? "primary" : "secondary" })],
      downloading: () => [button("Pausar", () => api.pauseLocal(repo))],
      verifying: () => [],
      info: () => [],
      paused: () => [button("Reanudar", () => api.downloadLocal(repo)), remove()],
      error: () => [button("Reintentar", () => api.downloadLocal(repo)), remove()],
      ready: () => [
        ...(local.engine.installed ? [action("Usar", () => onUse(`local:${repo}`),
          { className: "primary", name: `Usar ${name}`, done: () => dialog.close() })] : []),
        ...(model.vision || model.adding_vision ? []
          : [button("Activar imágenes", () => api.downloadLocal(repo))]),
        remove(),
      ],
    };
    const remove = () => button("Borrar", async () => {
      if (confirm(`¿Borrar ${name} de tu equipo? Tendrías que descargarlo de nuevo.`)) await api.deleteLocal(repo);
    });

    const facts = [`Licencia ${model.license ?? "según su página"}`];
    if (model.fit && model.state !== "ready") facts.unshift(FIT[model.fit]);
    if (model.gb != null) facts.unshift(gb(model.gb));
    const summary = model.description ?? details(model);
    const info = el("div", {},
      el("strong", {}, name),
      ...(repo === local.recommended && model.state === "available"
        ? [" ", el("span", { className: "tag" }, "Recomendado para tu equipo")] : []),
      ...(summary ? [el("p", {}, summary)] : []),
      el("p", { className: "note" }, `${facts.join(". ")}. `,
        el("a", { href: `https://huggingface.co/${repo}`, target: "_blank", rel: "noopener",
          attrs: { "aria-label": `Ficha de ${name} en Hugging Face`, "data-key": `ficha ${repo}` } }, "Ver ficha")));

    if (["downloading", "paused", "error"].includes(model.state) && model.done) {
      const percent = Math.floor((model.done / total) * 100);
      info.append(
        el("progress", { max: total, value: model.done, attrs: { "aria-label": `Descarga de ${name}` } }),
        el("p", { className: "note" },
          `${percent} % (${gb(model.done / 1e9)} de ${gb(total / 1e9)})${model.state === "paused" ? ". En pausa" : ""}`));
    } else if (model.state === "downloading") {
      info.append(el("p", { className: "note" }, "Preparando la descarga. Puede tardar unos minutos…"));
    } else if (model.state === "verifying") {
      info.append(el("p", { className: "note" }, "Comprobando que ha llegado bien…"));
    }
    if (model.error) info.append(el("p", { className: "note error" }, model.error));
    return el("li", {}, info, el("div", { className: "row-actions" }, ...buttons[model.state]()));
  }

  function engineNodes({ installed, installing, error }) {
    if (installing) return [el("p", { className: "engine" }, "Instalando llama.cpp, el motor que ejecuta los modelos…")];
    const downloaded = local.models.some((m) => m.state !== "available");
    if (installed || (!error && !downloaded)) return [];
    return [el("div", { className: "engine" },
      el("p", {}, error
        ? `${error} Reinténtalo o instala llama.cpp a mano desde `
        : "Falta llama.cpp, el motor que ejecuta los modelos. También puedes instalarlo a mano desde ",
        el("a", { href: "https://llama.app", target: "_blank", rel: "noopener" }, "llama.app"), "."),
      action("Instalar motor", act(api.installEngine), { className: "primary" }))];
  }

  function renderLocal() {
    const first = local.engine.installed ? ""
      : " Con la primera descarga se instala también llama.cpp, el programa gratuito que los ejecuta.";
    $("local-lead").textContent = "Modelos gratuitos de Hugging Face que funcionan sin conexión. Lo que escribes no sale de tu equipo, salvo que "
      + `sigas la misma conversación con un modelo de la nube. Tu equipo tiene ${gb(local.ram_gb)} de memoria y ${gb(local.free_gb)} libres en disco.${first}`;
    replace($("engine"), engineNodes(local.engine));
    replace($("local"), local.models.map(localRow));
    const known = new Set(local.models.map((m) => m.repo));
    replace($("results"), results.filter((m) => !known.has(m.repo))
      .map((m) => localRow({ ...m, state: m.runs ? "available" : "info" })));
    if (!$("search-category").options.length) {
      $("search-category").append(...local.categories.map((c) => el("option", { value: c.key }, c.name)));
    }
  }

  async function refreshLocal() {
    clearTimeout(timer);
    const next = await api.getLocal();
    if (JSON.stringify(next) !== JSON.stringify(local)) {
      local = next;
      renderLocal();
      const now = local.models.filter((m) => m.state === "ready").map((m) => m.repo + m.vision).join();
      if (now !== ready) onChange();
      ready = now;
    }
    const active = local.engine.installing
    || local.models.some((m) => m.adding_vision || ["downloading", "verifying"].includes(m.state));
    // Se sigue consultando aunque cierres la pantalla, para que el modelo aparezca al terminar.
    if (active) timer = setTimeout(() => refreshLocal().catch(() => {}), POLL_MS);
  }

  $("search").addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = $("search-input").value.trim();
    const category = local?.categories.find((c) => c.key === $("search-category").value);
    if (!category) return;
    $("search-note").textContent = "Buscando…";
    try {
      results = await api.searchLocal(query, category.key);
      const warning = category.runs
        ? `Publicados por la comunidad: revisa la ficha antes de descargar. ${category.note}`
        : "La app aún no puede ejecutar modelos de esta categoría. Puedes consultar su ficha.";
      $("search-note").textContent = results.length ? warning
        : `No hay modelos compatibles${query ? ` con «${query}»` : ""} en «${category.name}».`;
    } catch (error) {
      results = [];
      $("search-note").textContent = error.message;
    }
    renderLocal();
  });
  $("models-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  return async function open() {
    dialog.showModal();
    try {
      const [providers] = await Promise.all([api.getCloud(), refreshLocal()]);
      $("cloud").replaceChildren(...providers.map(cloudCard));
    } catch (error) {
      $("cloud").replaceChildren(el("p", { className: "note error", attrs: { role: "alert" } }, error.message));
    }
  };
}
