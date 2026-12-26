"""Imitación de Hugging Face, Anthropic y OpenAI para probar sin red ni claves."""
import asyncio
import hashlib
import json

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse

GOOD_KEY = "clave-de-prueba-1234"
MODEL = b"GGUF" + bytes(range(256)) * 12000  # unos 3 MB
VISION = b"GGUF-vision"
web = FastAPI()
web.state.requests = []
web.state.corrupt = False
web.state.slow = 0.0


def events(items):
    for item in items:
        yield f"event: {item['type']}\ndata: {json.dumps(item)}\n\n"


# ---------- Hugging Face ----------

@web.get("/hf/api/models")
def search(search: str):
    base = {"downloads": 1234, "pipeline_tag": "text-generation", "tags": ["gguf", "license:mit"]}
    return [{**base, "id": "autor/Mini-GGUF"}, {**base, "id": "autor/Privado-GGUF", "gated": "auto"},
            {**base, "id": "autor/Voz-GGUF", "pipeline_tag": "text-to-speech"},
            {**base, "id": "autor/Vacio-GGUF"}]


@web.get("/hf/api/models/{org}/{repo}/tree/main")
def tree(org: str, repo: str):
    if repo == "Vacio-GGUF":
        return [{"type": "file", "path": "README.md", "size": 1}]
    lfs = {"oid": hashlib.sha256(MODEL).hexdigest(), "size": len(MODEL)}
    vision = {"oid": hashlib.sha256(VISION).hexdigest(), "size": len(VISION)}
    return [
        {"type": "file", "path": "mmproj-Q4_K_M.gguf", "size": len(VISION), "lfs": vision},
        {"type": "file", "path": "m-Q8_0.gguf", "size": len(MODEL), "lfs": lfs},
        {"type": "file", "path": "m-Q4_K_M.gguf", "size": len(MODEL), "lfs": lfs},
    ]


@web.get("/hf/{org}/{repo}/resolve/main/{file:path}")
async def resolve(file: str, wanted: str = Header("", alias="Range")):
    assert file in ("m-Q4_K_M.gguf", "mmproj-Q4_K_M.gguf", "sub/m-Q4_K_M.gguf")
    start = int(wanted.removeprefix("bytes=").rstrip("-") or 0)
    if file == "m-Q4_K_M.gguf" or file.endswith("/m-Q4_K_M.gguf"):
        web.state.requests.append(start)
    payload = VISION if "mmproj" in file else MODEL
    data = b"X" * len(payload) if web.state.corrupt else payload

    async def body():
        for i in range(start, len(data), 100_000):
            yield data[i:i + 100_000]
            await asyncio.sleep(web.state.slow)
    return StreamingResponse(body(), 206 if wanted else 200)


# ---------- Anthropic ----------

@web.get("/anthropic/v1/models")
def claude_models(authorization: str = Header("")):
    if authorization != f"Bearer {GOOD_KEY}":
        return JSONResponse({"type": "error", "error": {"type": "authentication_error", "message": "x"}}, 401)
    return {"data": [{"type": "model", "id": f"claude-{n}", "display_name": f"Claude {n}", "lifecycle": "active",
                      "created_at": f"2026-0{n}-01T00:00:00Z", "max_tokens": 1000 * n} for n in (1, 2, 3, 4, 5, 6)],
            "has_more": False, "first_id": None, "last_id": None}


@web.post("/anthropic/v1/messages")
async def claude(request: Request):
    body = await request.json()
    web.state.requests.append(body)
    roles = [m["role"] for m in body["messages"]]
    if any(a == b for a, b in zip(roles, roles[1:])):
        return JSONResponse({"type": "error", "error": {"type": "invalid_request_error",
                             "message": "roles must alternate"}}, 400)
    last = body["messages"][-1]["content"]
    text = last if isinstance(last, str) else " ".join(
        p.get("text", "") for p in last if isinstance(p, dict))
    stop = "refusal" if "prohibido" in text else "end_turn"
    usage = {"input_tokens": 1, "output_tokens": 1}
    return StreamingResponse(events([
        {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "content": [],
         "model": body["model"], "stop_reason": None, "stop_sequence": None, "usage": usage}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        *({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}}
          for t in ("Hola desde ", "Claude")),
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": usage},
        {"type": "message_stop"},
    ]), media_type="text/event-stream")


# ---------- OpenAI ----------

@web.get("/openai/v1/models")
def gpt_models(authorization: str = Header("")):
    if authorization != f"Bearer {GOOD_KEY}":
        return JSONResponse({"error": {"message": "bad", "code": "invalid_api_key"}}, 401)
    ids = ["gpt-6-sol", "gpt-6.3-astra", "gpt-6-sol-2026-09-22", "gpt-image-2.5-flare", "gpt-live-1.2",
           "gpt-6.2-cyber", "text-embedding-3-small", "gpt-4o-transcribe", "chat-latest"]
    return {"object": "list", "data": [{"id": m, "object": "model", "created": i, "owned_by": "openai"}
                                       for i, m in enumerate(ids)]}


@web.post("/openai/v1/responses")
async def gpt(request: Request):
    body = await request.json()
    web.state.requests.append(body)
    if "saldo" in body["input"][-1]["content"]:
        return JSONResponse({"error": {"message": "quota", "code": "insufficient_quota"}}, 429,
                            {"x-should-retry": "false"})
    return StreamingResponse(events([
        *({"type": "response.output_text.delta", "delta": t, "item_id": "i", "output_index": 0,
           "content_index": 0, "sequence_number": n, "logprobs": []} for n, t in enumerate(("Hola desde ", "GPT"))),
        {"type": "response.completed", "sequence_number": 9, "response": {
            "id": "r", "object": "response", "created_at": 0, "model": body["model"], "output": [],
            "parallel_tool_calls": False, "tool_choice": "auto", "tools": []}},
    ]), media_type="text/event-stream")


# ---------- Gemini ----------

@web.get("/gemini/models")
def gemini_models(x_goog_api_key: str = Header("")):
    if x_goog_api_key != GOOD_KEY:
        return JSONResponse({"error": {"message": "bad key"}}, 401)
    return {"models": [
        {"name": "models/gemini-3.8-flash", "displayName": "Gemini 3.8 Flash",
         "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-2.5-pro", "displayName": "Gemini 2.5 Pro",
         "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-2.5-flash-image", "displayName": "Imagen",
         "supportedGenerationMethods": ["generateContent"]},
    ]}


@web.post("/gemini/openai/chat/completions")
async def gemini_chat(request: Request):
    body = await request.json()
    web.state.requests.append(body)
    last = body["messages"][-1]["content"]
    text = last if isinstance(last, str) else "hola"

    async def chunks():
        for i, piece in enumerate(("Hola desde ", "Gemini")):
            payload = {"id": "g", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                       "choices": [{"index": 0, "delta": {"content": piece},
                                    "finish_reason": "stop" if i == 1 else None}]}
            yield f"data: {json.dumps(payload)}\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(chunks(), media_type="text/event-stream")
