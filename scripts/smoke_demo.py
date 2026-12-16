"""Smoke-test a running deployment through the public demo flow.

Usage: python scripts/smoke_demo.py https://your-deployment.example
Exits non-zero if any suggested question fails or a row filter is missing."""
import sys
import time

import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
client = httpx.Client(base_url=base, timeout=60)
for _ in range(30):
    try:
        if client.get("/ready").status_code == 200:
            break
    except httpx.HTTPError:
        pass
    time.sleep(2)
else:
    raise SystemExit("API never became ready")

assert client.get("/").status_code == 200, "frontend missing"
session = client.post("/api/demo/session")
session.raise_for_status()
data = session.json()
headers = {"Authorization": f"Bearer {data['access_token']}"}
failures = 0
for suggestion in data["suggestions"]:
    response = client.post("/api/chat", headers=headers,
                           json={"conversation_id": data["conversation_id"], "message": suggestion["text"]})
    ok = response.status_code == 200
    body = response.json() if ok else {}
    if ok and body.get("sql"):
        ok = "tenant_code = 'demo'" in body["sql"]["query"]
    if ok and suggestion["mode"] != "database":
        ok = any(c["type"] == "document" for c in body["citations"])
    failures += not ok
    print(("PASS" if ok else "FAIL"), suggestion["mode"], "|", suggestion["text"])
    time.sleep(0.5)
sys.exit(1 if failures else 0)
