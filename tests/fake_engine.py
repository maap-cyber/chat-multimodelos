#!/usr/bin/env python3
"""Sustituto de llama-server: mismos argumentos y API, sin modelo real."""
import argparse
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

parser = argparse.ArgumentParser()
for flag in ("-m", "--host", "--port", "-c", "-np"):
    parser.add_argument(flag, required=True)
parser.add_argument("--no-webui", action="store_true")
parser.add_argument("--mmproj")
parser.add_argument("command", nargs="?")  # "llama serve …" o "llama-server …"
args = parser.parse_args()
if open(args.m, "rb").read(4) != b"GGUF":
    raise SystemExit("modelo no válido")
ready_at = time.time() + 0.3
# El servicio de llama.cpp registra el modelo sin la extensión, igual que el instalador oficial.
MODEL_ID = Path(args.m).stem


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if time.time() <= ready_at:
            self.send_response(503)
            self.end_headers()
            return
        if self.path.startswith("/v1/models"):
            if self.headers.get("Authorization") != f"Bearer {os.environ['LLAMA_API_KEY']}":
                self.send_response(401)
                self.end_headers()
                return
            body = json.dumps({"object": "list", "data": [{"id": MODEL_ID, "aliases": [MODEL_ID]}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers["Authorization"] != f"Bearer {os.environ['LLAMA_API_KEY']}":
            self.send_response(401)
            self.end_headers()
            return
        if body.get("model") != MODEL_ID:
            payload = json.dumps({"error": {"message": f"model '{body.get('model')}' not found",
                                            "type": "invalid_request_error", "code": 400}}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        last = body["messages"][-1]["content"]
        deltas = [{"reasoning_content": "mmm"}, *({"content": w + " "} for w in f"Local dice: {last}".split())]
        for i, delta in enumerate([*deltas, {}]):
            chunk = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                     "choices": [{"index": 0, "delta": delta,
                                  "finish_reason": "stop" if i == len(deltas) else None}]}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.02)
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *_):
        pass


HTTPServer((args.host, int(args.port)), Handler).serve_forever()
