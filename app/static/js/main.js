// Estado de la aplicación y conexión entre la interfaz y la API.
import * as api from "./api.js";
import { $, el } from "./dom.js";
import { renderMarkdown } from "./markdown.js";
import { createModelsPanel } from "./models-panel.js";
import { createPicker } from "./picker.js";
import { attachmentNode, createAttachments } from "./attachments.js";
import { createProjects } from "./projects.js";

const state = {
  models: [],
  modelId: null,
  localContext: 0,       // tokens que caben en los modelos locales
  conversations: [],     // resúmenes de la barra lateral
  activeId: null,        // null = conversación nueva, aún sin crear
  projects: [],
  projectId: null,       // proyecto abierto; null = sin proyecto
  messages: new Map(),   // id de conversación -> mensajes ya cargados
  streams: new Map(),    // id de conversación -> AbortController de la respuesta en curso
};

let creating = false;    // se está creando la conversación del primer mensaje
const modelOf = (id) => state.models.find((m) => m.id === id);
// Modelos que se pueden usar ahora: un proyecto «solo local» no ofrece los de la nube.
const usableModels = () => (state.projects.find((p) => p.id === state.projectId)?.local_only
  ? state.models.filter((m) => m.local) : state.models);
const activeMessages = () => state.messages.get(state.activeId) ?? [];

// ---------- Pintado ----------

function messageNode(message, color) {
  const node = el("article", { className: `message ${message.role}`, style: { "--model": color } });
  if (message.role === "user") {
    if (message.attachments?.length) {
      node.append(el("div", { className: "attachments" }, ...message.attachments.map(attachmentNode)));
    }
    node.append(el("div", { className: "body" }, message.content));
  } else {
    const model = modelOf(message.model_id);
    node.append(
      el("p", { className: "author" }, model?.name ?? message.model_name ?? message.model_id,
        ...(model ? [" ", el("span", {}, model.provider)] : [])),
      el("div", { className: "body" }, renderMarkdown(message.content)),
    );
    if (message.pending && !message.content) node.append(el("p", { className: "note" }, message.status ?? "Pensando…"));
    if (message.stopped && !message.error) node.append(el("p", { className: "note" }, "Respuesta incompleta"));
  }
  if (message.error) node.append(el("p", { className: "note error" }, message.error));
  return node;
}

// Un mensaje tuyo lleva el color del modelo que lo contesta.
function colorAt(messages, index) {
  const reply = messages[index].role === "assistant" ? messages[index] : messages[index + 1];
  return modelOf(reply?.model_id)?.color ?? "var(--line)";
}

function renderThread() {
  const messages = activeMessages();
  $("thread").replaceChildren(...messages.map((m, i) => messageNode(m, colorAt(messages, i))));
  $("empty").hidden = messages.length > 0;
  scrollToEnd();
}

// Durante el streaming solo se repinta el último mensaje, una vez por fotograma.
let frame = 0;
function renderLast() {
  frame ||= requestAnimationFrame(() => {
    frame = 0;
    const messages = activeMessages();
    const last = $("thread").lastElementChild;
    if (!last || !messages.length) return;
    const scroll = $("scroll");
    const atEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 80;
    last.replaceWith(messageNode(messages.at(-1), colorAt(messages, messages.length - 1)));
    if (atEnd) scrollToEnd();
  });
}

const scrollToEnd = () => { $("scroll").scrollTop = $("scroll").scrollHeight; };

function conversationItem(conversation) {
  const active = conversation.id === state.activeId;
  const open = el("button", { type: "button", className: "open", title: conversation.title }, conversation.title);
  if (active) open.setAttribute("aria-current", "page");
  open.addEventListener("click", () => openConversation(conversation.id));
  const remove = el("button",
    { type: "button", className: "delete", attrs: { "aria-label": `Borrar ${conversation.title}` } }, "Borrar");
  remove.addEventListener("click", () => removeConversation(conversation));
  return el("li", { className: active ? "active" : "" }, open, remove);
}

function renderHistory() {
  renderProjects();
  const current = state.conversations.find((c) => c.id === state.activeId);
  $("chat-title").textContent = current?.title ?? "Nueva conversación";
}

// Avisa si el modelo elegido no va a poder leer todos los archivos del proyecto.
function projectWarning(model) {
  const files = state.projects.find((p) => p.id === state.projectId)?.files ?? [];
  const images = files.filter((f) => f.kind === "image");
  const readable = model.vision ? files : files.filter((f) => f.kind === "text");
  const tokens = readable.reduce((sum, f) => sum + f.tokens, 0);
  const warnings = [];
  if (images.length && !model.vision) {
    warnings.push(`${model.name} no puede leer estos archivos del proyecto: ${images.map((f) => f.name).join(", ")}.`);
  }
  if (model.local && tokens > state.localContext * 0.7) {
    warnings.push("Los archivos del proyecto ocupan casi todo el espacio de los modelos locales, o más: puede fallar.");
  }
  return warnings.join(" ");
}

function renderComposer() {
  const busy = state.streams.has(state.activeId);
  $("send").textContent = busy ? "Detener" : "Enviar";
  const model = modelOf(state.modelId);
  const projectImages = (state.projects.find((p) => p.id === state.projectId)?.files ?? [])
    .some((f) => f.kind === "image");
  const blind = (attachments.hasImages() || projectImages) && model && !model.vision;
  $("vision-note").textContent = blind ? `${model.name} no entiende imágenes. Elige otro modelo para enviarlas.` : "";
  $("project-note").textContent = model ? projectWarning(model) : "";
  $("send").disabled = !busy
    && (creating || !model || blind || attachments.isBusy() || !$("input").value.trim());
}

function selectModel(id) {
  state.modelId = id;
  try { localStorage.setItem("modelo", id); } catch { /* almacenamiento no disponible */ }
  renderModels();
}

function renderModels() {
  const models = usableModels();
  if (!models.some((m) => m.id === state.modelId)) state.modelId = models[0]?.id ?? null;
  updatePicker();
  const some = models.length > 0;
  let text = "Elige un modelo para empezar. Puedes cambiar en cualquier mensaje: el siguiente recibe toda la conversación.";
  if (!state.models.length) {
    text = "Añade tu primer modelo: descarga uno gratuito en tu equipo o conecta Claude, GPT o Gemini con tu clave.";
  } else if (!some) {
    text = "Este proyecto solo admite modelos locales y aún no tienes ninguno. Descarga uno para empezar.";
  }
  $("empty-text").textContent = text;
  $("empty-action").hidden = some;
  $("model-cards").replaceChildren(...models.map((model) => {
    const card = el("button",
      {
        type: "button",
        style: { "--model": model.color },
        attrs: { "aria-pressed": model.id === state.modelId },
      },
      el("strong", {}, model.name), el("span", {}, `${model.provider}. ${model.description}`));
    card.addEventListener("click", () => { selectModel(model.id); $("input").focus(); });
    return el("li", {}, card);
  }));
  renderComposer();
}

// Vuelve a pedir los modelos disponibles y conserva la elección si sigue siendo válida.
async function loadModels() {
  const { models, default: defaultId, local_context } = await api.getModels();
  state.models = models;
  state.localContext = local_context;
  let saved = state.modelId;
  try { saved ??= localStorage.getItem("modelo"); } catch { /* almacenamiento no disponible */ }
  state.modelId = modelOf(saved) ? saved : defaultId;
  renderModels();
}

function toggleSidebar(open) {
  document.body.classList.toggle("sidebar-open", open);
  $("menu-button").setAttribute("aria-expanded", open);
}

function showError(message) {
  $("empty").hidden = true;
  $("thread").replaceChildren(el("p", { className: "note error", attrs: { role: "alert" } }, message));
}

// ---------- Acciones ----------

// `projectId` solo cuenta en una conversación nueva; las demás ya tienen el suyo.
function setActive(id, projectId = null) {
  state.activeId = id;
  state.projectId = id ? state.conversations.find((c) => c.id === id)?.project_id ?? null : projectId;
  window.history.replaceState(null, "", id ? `#${id}` : location.pathname);
  toggleSidebar(false);
  renderHistory();
  renderThread();
  renderModels();
}

async function openConversation(id) {
  if (!state.messages.has(id)) {
    try {
      state.messages.set(id, (await api.getConversation(id)).messages);
    } catch (error) {
      setActive(null);
      if (error.status !== 404) showError(error.message);
      return;
    }
  }
  setActive(id);
  // Al volver a una conversación, se propone el último modelo que respondió.
  const last = state.messages.get(id).findLast((m) => m.role === "assistant");
  if (usableModels().some((m) => m.id === last?.model_id)) selectModel(last.model_id);
}

async function removeConversation({ id, title }) {
  if (!confirm(`¿Borrar «${title}»? No se puede deshacer.`)) return;
  state.streams.get(id)?.abort();
  try {
    await api.deleteConversation(id);
  } catch (error) {
    if (error.status !== 404) return alert(error.message);
  }
  state.messages.delete(id);
  state.conversations = state.conversations.filter((c) => c.id !== id);
  if (state.activeId === id) setActive(null, state.projectId);
  else renderHistory();
}

async function send() {
  const content = $("input").value.trim();
  const modelId = state.modelId;
  if ($("send").disabled || !content || !modelId || creating || state.streams.has(state.activeId)) return;

  let id = state.activeId;
  if (!id) {
    creating = true;
    renderComposer();
    try {
      const conversation = await api.createConversation(state.projectId);
      id = conversation.id;
      state.conversations.unshift(conversation);
      state.messages.set(id, []);
      setActive(id);
    } catch (error) {
      return showError(error.message);
    } finally {
      creating = false;
      renderComposer();
    }
  }

  const answer = {
    role: "assistant", content: "", model_id: modelId, model_name: modelOf(modelId).name, pending: true,
  };
  const files = attachments.take();
  state.messages.get(id).push({ role: "user", content, attachments: files }, answer);
  const controller = new AbortController();
  state.streams.set(id, controller);
  $("input").value = "";
  resizeInput();
  renderThread();
  renderComposer();

  // Puedes abrir otra conversación mientras esta sigue respondiendo.
  const isActive = () => state.activeId === id;
  let ended = false;
  try {
    for await (const { name, data } of api.sendMessage(id, content, modelId, files, controller.signal)) {
      if (name === "start") {
        const summary = state.conversations.find((c) => c.id === id);
        if (summary) {
          summary.title = data.title;
          state.conversations = [summary, ...state.conversations.filter((c) => c !== summary)];
        }
        renderHistory();
      } else if (name === "status") {
        answer.status = data.text;
        if (isActive()) renderLast();
      } else if (name === "delta") {
        answer.content += data.text;
        if (isActive()) renderLast();
      } else if (name === "error") {
        ended = true;
        answer.error = data.message;
      } else if (name === "done") {
        ended = true;
      }
    }
    if (!ended) answer.error = "La respuesta se ha cortado antes de terminar.";
  } catch (error) {
    if (error.name === "AbortError") answer.stopped = true;
    else if (error.status) {
      // El servidor ha rechazado el mensaje: se recupera el cuadro para reintentar.
      state.messages.get(id).splice(-2, 2);
      if (isActive()) {
        $("input").value = content;
        resizeInput();
        attachments.restore(files);
        renderThread();
      }
      answer.error = error.message;
    } else answer.error = error.message;
  } finally {
    answer.pending = false;
    state.streams.delete(id);
    if (isActive()) {
      renderLast();
      renderComposer();
      $("status").textContent = answer.error ?? (answer.stopped ? "Respuesta detenida" : "Respuesta terminada");
    }
  }
}

// ---------- Eventos ----------

function resizeInput() {
  const input = $("input");
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight}px`;
}

$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  const stream = state.streams.get(state.activeId);
  if (stream) stream.abort();
  else send();
});
$("input").addEventListener("input", () => { resizeInput(); renderComposer(); });
$("input").addEventListener("keydown", (event) => {
  // Intro envía; Mayús+Intro añade una línea.
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  send();
});
$("new-chat").addEventListener("click", () => { setActive(null, state.projectId); $("input").focus(); });
$("menu-button").addEventListener("click", () => toggleSidebar(true));
$("scrim").addEventListener("click", () => toggleSidebar(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") toggleSidebar(false);
});

// ---------- Arranque ----------

const attachments = createAttachments({
  onChange: () => renderComposer(),
  getModel: () => modelOf(state.modelId),
});

const updatePicker = createPicker({
  getModels: usableModels,
  getSelected: () => state.modelId,
  onSelect: selectModel,
});

const openModels = createModelsPanel({
  onChange: () => loadModels().catch((error) => alert(error.message)),
  onUse: async (id) => {
    await loadModels();
    selectModel(id);
    $("input").focus();
  },
});
for (const button of document.querySelectorAll("[data-open-models]")) {
  button.addEventListener("click", () => { toggleSidebar(false); openModels(); });
}

const renderProjects = createProjects({
  state,
  conversationItem,
  openProject: (id) => setActive(null, id),
  onChange: () => { renderHistory(); renderModels(); },
});

async function start() {
  try {
    const [conversations, projects] = await Promise.all([
      api.getConversations(), api.getProjects(), loadModels(),
    ]);
    state.conversations = conversations;
    state.projects = projects;
    renderHistory();
    if (location.hash.length > 1) await openConversation(location.hash.slice(1));
    renderComposer();
  } catch (error) {
    showError(error.message);
  }
}

start();
