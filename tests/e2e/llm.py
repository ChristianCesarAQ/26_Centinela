"""Modelo simulado y determinista, compatible con la API de Chat Completions.

Responde con confianza alta solo ante un escaneo evidente. No valida la calidad de un
modelo real: permite comprobar el resto del sistema sin coste, red ni variabilidad.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer

SCAN_PORTS = 50


def assess(prompt):
    alert, _ = json.JSONDecoder().raw_decode(prompt, prompt.index("{"))
    ports = alert["features"]["dst_ports_distinct"]
    scan = ports >= SCAN_PORTS
    return {
        "action": "quarantine_host",
        "confidence": 0.95 if scan else 0.1,
        "ttl_min": 1,
        "rationale": f"Respuesta simulada: {ports} puertos distintos.",
        "precedent_ids": [],
    }


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        message = {
            "role": "assistant",
            "content": json.dumps(assess(request["messages"][-1]["content"])),
        }
        body = json.dumps(
            {
                "id": "simulado",
                "object": "chat.completion",
                "created": 0,
                "model": request["model"],
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
