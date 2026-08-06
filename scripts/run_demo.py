"""Exercise database, document, and hybrid chat against the Docker demo stack."""
import json, os, time
from pathlib import Path
import httpx

BASE="http://localhost:8000"; client=httpx.Client(base_url=BASE,timeout=120)
for _ in range(60):
    try:
        if client.get("/health").status_code==200: break
    except Exception: pass
    time.sleep(2)
else: raise SystemExit("API did not become healthy")
login=client.post("/api/auth/login",json={"tenant_code":"demo","email":"admin@example.com","password":"ChangeMe123!"}); login.raise_for_status(); headers={"Authorization":"Bearer "+login.json()["access_token"]}
connections=client.get("/api/database-connections",headers=headers).json()
if connections: cid=connections[0]["id"]
else:
    r=client.post("/api/database-connections",headers=headers,json={"name":"Demo Business DB","database_type":"postgresql","host":os.getenv("DEMO_DB_HOST","business-db"),"port":int(os.getenv("DEMO_DB_PORT","5432")),"database_name":"business","username":"chat_readonly","password":"readonly_demo_password","ssl_enabled":False}); r.raise_for_status(); cid=r.json()["id"]
for path in [f"/api/database-connections/{cid}/test",f"/api/database-connections/{cid}/sync-schema"]:
    r=client.post(path,headers=headers); r.raise_for_status()
user_id=client.get("/api/auth/me",headers=headers).json()["id"]
for table in client.get(f"/api/database-connections/{cid}/tables",headers=headers).json():
    column_rules={column["id"]:{"can_read":True,"can_filter":True,"can_aggregate":True} for column in table["columns"]}
    r=client.post("/api/permissions",headers=headers,json={"user_id":user_id,"table_id":table["id"],"can_read":True,"row_filter":{"tenant_code":"demo"},"columns":column_rules}); r.raise_for_status()
kbs=client.get("/api/knowledge-bases",headers=headers).json()
if kbs: kid=kbs[0]["id"]
else:
    r=client.post("/api/knowledge-bases",headers=headers,json={"name":"Demo Contracts","description":"Assignment demonstration documents"}); r.raise_for_status(); kid=r.json()["id"]
existing=client.get("/api/files",headers=headers).json()
if not existing:
    path=Path("demo/documents/contract.txt")
    with path.open("rb") as handle:
        r=client.post("/api/files/upload",headers=headers,data={"knowledge_base_id":kid},files={"file":(path.name,handle,"text/plain")}); r.raise_for_status()
r=client.post("/api/conversations",headers=headers,json={"title":"Complete assignment demo","database_connection_ids":[cid],"knowledge_base_ids":[kid]}); r.raise_for_status(); conversation=r.json()["id"]
questions=[
 ("database","What is the total invoice value?"),
 ("document","What is the approved contract value in the uploaded contract?"),
 ("hybrid","Compare the total invoice value with the approved value in the uploaded contract.")]
results=[]
for expected,question in questions:
    r=client.post("/api/chat",headers=headers,json={"conversation_id":conversation,"message":question,"database_connection_ids":[cid],"knowledge_base_ids":[kid]}); r.raise_for_status(); result=r.json(); assert result["intent"]==expected; results.append(result)
Path("demo/results.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
print("Demo passed: database, document, and hybrid chat. Evidence saved to demo/results.json")
