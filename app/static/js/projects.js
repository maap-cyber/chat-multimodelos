// Proyectos: lista de la barra lateral, selector de la cabecera y acciones.
import * as api from "./api.js";
import { attachmentNode } from "./attachments.js";
import { $, el } from "./dom.js";

// `state` es el de main.js. `openProject(id)` abre una conversación nueva en ese proyecto
// (o sin proyecto, con null), `conversationItem` pinta una conversación de la lista y
// `onChange` repinta la página cuando cambia el proyecto o sus ajustes.
export function createProjects({ state, openProject, conversationItem, onChange }) {
  let uploading = false;
  let shown = null;  // proyecto cuyos ajustes están en pantalla
  const find = (id) => state.projects.find((p) => p.id === id);
  const inProject = (id) => state.conversations.filter((c) => (c.project_id ?? null) === id);

  function projectItem(project) {
    const open = project.id === state.projectId;
    const conversations = inProject(project.id);
    const button = el("button",
      { type: "button", className: "project-name", title: project.name, attrs: { "aria-expanded": open } },
      el("span", {}, project.name), el("small", {}, conversations.length));
    button.addEventListener("click", () => { openProject(project.id); $("input").focus(); });
    const node = el("li", { className: open ? "project open" : "project" }, button);
    if (open) {
      const items = conversations.length ? conversations.map(conversationItem)
        : [el("li", { className: "none" }, "Escribe un mensaje para empezar")];
      node.append(el("ul", { className: "history" }, ...items));
    }
    return node;
  }

  function render() {
    $("projects").replaceChildren(...state.projects.map(projectItem));

    const loose = inProject(null);
    $("history").replaceChildren(...(loose.length ? loose.map(conversationItem)
      : [el("li", { className: "none" }, "Aún no hay conversaciones")]));

    const select = $("project-select");
    select.hidden = !state.projects.length;
    select.replaceChildren(
      el("option", { value: "" }, "Sin proyecto"),
      ...state.projects.map((p) => el("option", { value: p.id }, p.local_only ? `${p.name} (solo local)` : p.name)));
    select.value = state.projectId ?? "";

    const project = find(state.projectId);
    $("project-bar").hidden = !project;
    $("project-title").textContent = project?.name ?? "";
    // Solo se rellenan al cambiar de proyecto, para no pisar lo que estés escribiendo.
    if (project && shown !== project.id) {
      $("project-instructions").value = project.instructions;
      $("project-local").checked = project.local_only;
      $("project-saved").textContent = "Los cambios se guardan solos al salir del campo.";
    }
    if (shown !== (project?.id ?? null)) $("project-error").textContent = "";
    shown = project?.id ?? null;
    if (project) renderFiles(project);
  }

  function renderFiles(project) {
    $("project-files").replaceChildren(...project.files.map((file) => {
      const node = attachmentNode(file);
      const remove = el("button",
        { type: "button", attrs: { "aria-label": `Quitar ${file.name} del proyecto` } }, "Quitar");
      remove.addEventListener("click", attempt(async () => {
        if (!confirm(`¿Quitar «${file.name}» del proyecto? Los modelos dejarán de recibirlo.`)) return;
        await api.deleteProjectFile(project.id, file.id);
        project.files = project.files.filter((f) => f.id !== file.id);
        onChange();
      }));
      node.append(remove);
      return node;
    }));

    const number = (n) => Math.round(n).toLocaleString("es");
    const tokens = project.files.reduce((sum, f) => sum + f.tokens, 0);
    const notes = project.files.filter((f) => f.note).map((f) => `${f.name}: ${f.note}`);
    if (uploading) {
      notes.unshift("Leyendo el archivo…");
    } else if (!project.files.length) {
      notes.push("Los reciben todas las conversaciones del proyecto, en cada mensaje.");
    } else {
      const percent = Math.round((tokens / state.localContext) * 100);
      notes.unshift(`Ocupan unos ${number(tokens)} tokens, el ${percent} % de lo que cabe en tus modelos locales. `
        + "La conversación necesita sitio aparte.");
    }
    $("project-size").textContent = notes.join(" ");
    $("project-add").disabled = uploading;
  }

  async function addFiles(project, files) {
    const errors = [];
    uploading = true;
    render();
    for (const file of files) {
      try {
        project.files.push(await api.uploadAttachment(file, project.id));
      } catch (error) {
        errors.push(error.message);
      }
    }
    uploading = false;
    onChange();
    $("project-error").textContent = errors.join(" ");
  }

  // Pide un nombre; devuelve null si se cancela o se deja vacío.
  const askName = (text, current = "") => prompt(text, current)?.trim().slice(0, 80) || null;

  // Ejecuta una acción y, si falla, explica por qué.
  const attempt = (run) => async () => {
    try {
      await run();
    } catch (error) {
      alert(error.message);
      render();
    }
  };

  $("new-project").addEventListener("click", attempt(async () => {
    const name = askName("Nombre del proyecto");
    if (!name) return;
    const project = await api.createProject(name);
    state.projects.push(project);
    openProject(project.id);
    $("input").focus();
  }));

  $("project-rename").addEventListener("click", attempt(async () => {
    const project = find(state.projectId);
    const name = askName("Nuevo nombre del proyecto", project.name);
    if (!name) return;
    Object.assign(project, await api.updateProject(project.id, { name }));
    render();
  }));

  async function save(project, changes) {
    Object.assign(project, await api.updateProject(project.id, changes));
    if (shown === project.id) $("project-saved").textContent = "Cambios guardados.";
    onChange();
  }

  $("project-instructions").addEventListener("change", attempt(
    () => save(find(shown), { instructions: $("project-instructions").value })));

  $("project-local").addEventListener("change", attempt(async () => {
    const project = find(shown);
    const box = $("project-local");
    const local_only = box.checked;
    if (!local_only && !confirm(`Los modelos de la nube que uses en «${project.name}» recibirán la conversación entera y los archivos del proyecto. ¿Permitirlos?`)) {
      box.checked = true;
      return;
    }
    try {
      await save(project, { local_only });
    } catch (error) {
      box.checked = !local_only;
      throw error;
    }
  }));

  $("project-add").addEventListener("click", () => $("project-input").click());
  $("project-input").addEventListener("change", (event) => {
    const files = [...event.target.files];
    event.target.value = "";
    if (files.length) addFiles(find(shown), files);
  });

  $("project-delete").addEventListener("click", attempt(async () => {
    const project = find(state.projectId);
    const warning = project.local_only ? " Dejarán de estar limitadas a modelos locales." : "";
    if (!confirm(`¿Borrar el proyecto «${project.name}»? Sus conversaciones se conservan, sin proyecto; sus archivos se borran.${warning}`)) return;
    await api.deleteProject(project.id);
    state.projects = state.projects.filter((p) => p !== project);
    for (const conversation of inProject(project.id)) conversation.project_id = null;
    openProject(null);
  }));

  // En una conversación existente la mueve; en una nueva, elige dónde se creará.
  $("project-select").addEventListener("change", attempt(async () => {
    const projectId = $("project-select").value || null;
    const conversation = state.conversations.find((c) => c.id === state.activeId);
    const leaving = find(conversation?.project_id);
    if (leaving?.local_only && !find(projectId)?.local_only
      && !confirm(`Fuera de «${leaving.name}» podrás usar modelos de la nube, que recibirían la conversación entera. ¿Moverla?`)) {
      return render();
    }
    if (conversation) {
      await api.moveConversation(conversation.id, projectId);
      conversation.project_id = projectId;
      if (state.activeId !== conversation.id) return render();
    }
    state.projectId = projectId;
    onChange();
  }));

  return render;
}