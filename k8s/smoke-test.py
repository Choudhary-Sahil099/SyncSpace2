"""Local REST + WebSocket end-to-end smoke test, through Nginx."""
import asyncio
import json
import secrets
import urllib.parse
import urllib.request
import uuid

import websockets

BASE = "http://localhost:5173/api"
WS = "ws://localhost:5173"

def request(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as res:
        raw = res.read()
        return json.loads(raw) if raw else None

async def receive(ws, predicate):
    async with asyncio.timeout(15):
        while True:
            event = json.loads(await ws.recv())
            if event.get("type") == "error":
                raise RuntimeError(event)
            if predicate(event):
                return event

async def main():
    assert request("GET", "/ready")["ok"]
    prefix = "k8s_" + uuid.uuid4().hex[:12]
    a, b = [
        request("POST", "/auth/register", {"username": prefix + suffix, "password": secrets.token_urlsafe(24)})
        for suffix in ("_a", "_b")
    ]
    doc = request("POST", "/documents", {"title": "Kubernetes smoke test"}, a["token"])
    doc_id = doc["id"]
    path = "/documents/" + doc_id
    request("POST", path + "/share", {"username": b["user"]["username"], "role": "editor"}, a["token"])

    def address(token):
        return f"{WS}/ws/{doc_id}?token={urllib.parse.quote(token, safe='')}"

    async with websockets.connect(address(a["token"])) as wa, websockets.connect(address(b["token"])) as wb:
        await receive(wa, lambda e: e.get("type") == "init")
        await receive(wb, lambda e: e.get("type") == "init")
        op = uuid.uuid4().hex
        await wa.send(json.dumps({"type": "edit", "operation_id": op, "base_revision": 0, "pos": 0, "delete": 0, "insert": "Kubernetes OK"}))
        ack, event = await asyncio.gather(
            receive(wa, lambda e: e.get("type") == "ack" and e.get("operation_id") == op),
            receive(wb, lambda e: e.get("type") == "operation" and e.get("operation_id") == op),
        )
        assert ack["revision"] == event["revision"] == 1
        assert request("GET", path, token=b["token"])["content"] == "Kubernetes OK"
    request("DELETE", path, token=a["token"])
    print("PASS: readiness, registration, sharing, WebSocket edit/ack, fan-out, and REST state.")

if __name__ == "__main__":
    asyncio.run(main())
