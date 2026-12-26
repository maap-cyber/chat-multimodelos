// Única capa que habla con el servidor.

async function request(path, { method = "GET", body, signal } = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("No hay conexión con el servidor. Comprueba que sigue en marcha.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const error = new Error(
      typeof data.detail === "string" ? data.detail : `El servidor ha respondido con un error ${response.status}.`,
    );
    error.status = response.status;
    throw error;
  }
  return response;
}

const json = async (...args) => (await request(...args)).json();

export const getModels = () => json("/models");

export const getCloud = () => json("/cloud");
export const connectCloud = (key, api_key) => json(`/cloud/${key}`, { method: "PUT", body: { api_key } });
export const disconnectCloud = (key) => json(`/cloud/${key}`, { method: "DELETE" });
export const refreshCloud = (key) => json(`/cloud/${key}/refresh`, { method: "POST" });
export const setVisible = (key, ids) => json(`/cloud/${key}/visible`, { method: "PUT", body: { ids } });

export const getLocal = () => json("/local");
export const searchLocal = (query, category) => json(`/local/search?${new URLSearchParams({ q: query, category })}`);
export const installEngine = () => request("/local/engine", { method: "POST" });
export const downloadLocal = (repo) => request("/local/download", { method: "POST", body: { repo } });
export const pauseLocal = (repo) => request("/local/pause", { method: "POST", body: { repo } });
export const deleteLocal = (repo) => request("/local/delete", { method: "POST", body: { repo } });

export const getConversations = () => json("/conversations");
export const getConversation = (id) => json(`/conversations/${encodeURIComponent(id)}`);
export const createConversation = (project_id) =>
  json("/conversations", { method: "POST", body: { project_id } });
export const moveConversation = (id, project_id) =>
  request(`/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: { project_id } });

export const getProjects = () => json("/projects");
export const createProject = (name) => json("/projects", { method: "POST", body: { name } });
export const updateProject = (id, changes) => json(`/projects/${id}`, { method: "PATCH", body: changes });
export const deleteProject = (id) => request(`/projects/${id}`, { method: "DELETE" });
export const deleteConversation = (id) =>
  request(`/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });

// Envía un mensaje y va entregando los eventos { name, data } de la respuesta.
export async function* sendMessage(id, content, modelId, attachments, signal) {
  const response = await request(`/conversations/${encodeURIComponent(id)}/messages`, {
    method: "POST",
    body: { content, model_id: modelId, attachments: attachments.map((a) => a.id) },
    signal,
  });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop(); // el último puede estar incompleto
    for (const block of blocks) {
      const [event, data] = block.split("\n");
      yield { name: event.slice("event: ".length), data: JSON.parse(data.slice("data: ".length)) };
    }
  }
}

export const deleteAttachment = (id) => request(`/attachments/${id}`, { method: "DELETE" });

export const deleteProjectFile = (id, fileId) =>
  request(`/projects/${id}/files/${fileId}`, { method: "DELETE" });

// Con `projectId`, el archivo se añade al proyecto en vez de a un mensaje.
export async function uploadAttachment(file, projectId = null) {
  const query = new URLSearchParams({ name: file.name });
  const path = projectId ? `/api/projects/${projectId}/files` : "/api/attachments";
  const response = await fetch(`${path}?${query}`, { method: "POST", body: file });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail ?? "No se ha podido subir el archivo.");
  return data;
}
