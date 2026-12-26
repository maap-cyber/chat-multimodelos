// Archivos adjuntos: botón, pegar y arrastrar en el cuadro de mensaje.
import * as api from "./api.js";
import { $, el } from "./dom.js";

const MAX_FILES = 5;

// Cómo se ve un adjunto, en el cuadro de mensaje y en la conversación.
export function attachmentNode({ id, name, kind }) {
  return el("span", { className: "attachment" },
    ...(kind === "image" ? [el("img", { src: `/api/attachments/${id}`, alt: "", loading: "lazy" })] : []),
    el("span", {}, name));
}

export function createAttachments({ onChange, getModel }) {
  let files = [];       // ya subidos, a la espera de enviarse
  let uploading = 0;
  let error = "";

  function render() {
    const nodes = files.map((file) => {
      const node = attachmentNode(file);
      const remove = el("button",
        { type: "button", attrs: { "aria-label": `Quitar ${file.name}` } }, "Quitar");
      remove.addEventListener("click", () => {
        files = files.filter((f) => f !== file);
        api.deleteAttachment(file.id).catch(() => {});
        render();
      });
      node.append(remove);
      return node;
    });
    const notes = files.filter((f) => f.note).map((f) => `${f.name}: ${f.note}`);
    if (uploading) notes.push("Leyendo el archivo…");
    $("attachments").replaceChildren(...nodes);
    $("attachments-note").textContent = notes.join(" ");
    $("attachments-error").textContent = error;
    onChange();
  }

  // Aviso si el modelo elegido no puede leer imágenes; vacío si puede.
  function rejection(name) {
    const model = getModel();
    return model && !model.vision
      ? `No se ha adjuntado «${name}»: ${model.name} no entiende imágenes. Elige antes otro modelo.` : "";
  }

  async function add(list) {
    error = "";
    for (const file of list) {
      if (file.type.startsWith("image/") && rejection(file.name)) {
        error = rejection(file.name);
        continue;
      }
      if (files.length + uploading >= MAX_FILES) {
        error = `Puedes adjuntar hasta ${MAX_FILES} archivos por mensaje.`;
        break;
      }
      uploading += 1;
      render();
      try {
        const uploaded = await api.uploadAttachment(file);
        // Un PDF escaneado también son imágenes, pero solo se sabe después de leerlo.
        const problem = uploaded.kind === "image" ? rejection(file.name) : "";
        if (problem) {
          error = problem;
          api.deleteAttachment(uploaded.id).catch(() => {});
        } else {
          files.push(uploaded);
        }
      } catch (problem) {
        error = problem.message;
      }
      uploading -= 1;
    }
    render();
  }

  $("attach").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", (event) => {
    add([...event.target.files]);
    event.target.value = "";
  });
  $("input").addEventListener("paste", (event) => {
    if (!event.clipboardData.files.length) return;
    event.preventDefault();
    add([...event.clipboardData.files]);
  });
  document.addEventListener("dragover", (event) => event.preventDefault());
  document.addEventListener("drop", (event) => {
    event.preventDefault();
    if (event.dataTransfer.files.length && !$("models").open) add([...event.dataTransfer.files]);
  });

  return {
    isBusy: () => uploading > 0,
    hasImages: () => files.some((f) => f.kind === "image"),
    clearError() {
      error = "";
      $("attachments-error").textContent = "";
    },
    // Entrega los adjuntos al mensaje que se envía y vacía la lista.
    take() {
      const taken = files;
      files = [];
      error = "";
      render();
      return taken;
    },
    restore(taken) {
      files = taken;
      render();
    },
  };
}