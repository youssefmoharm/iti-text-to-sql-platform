"""Extended live API verification for streaming, roles, masking, and traceability."""
import time
import httpx

client=httpx.Client(base_url="http://localhost:8000",timeout=120)
login=client.post("/api/auth/login",json={"tenant_code":"demo","email":"admin@example.com","password":"ChangeMe123!"}); login.raise_for_status(); admin={"Authorization":"Bearer "+login.json()["access_token"]}
assert client.get("/ready").json()["status"]=="ready"
connections=client.get("/api/database-connections",headers=admin).json(); assert connections; cid=connections[0]["id"]
kbs=client.get("/api/knowledge-bases",headers=admin).json(); assert kbs; kid=kbs[0]["id"]
conversation=client.post("/api/conversations",headers=admin,json={"title":"SSE verification","database_connection_ids":[cid],"knowledge_base_ids":[kid]}).json()
stream=client.post("/api/chat/stream",headers=admin,json={"conversation_id":conversation["id"],"message":"What is the approved contract value?"}); stream.raise_for_status()
assert all(event in stream.text for event in ["event: status","event: answer_delta","event: completed"])

suffix=str(int(time.time())); email=f"analyst-{suffix}@demo.test"; password="AnalystPass123!"
analyst=client.post("/api/users",headers=admin,json={"email":email,"full_name":"Demo Analyst","password":password}); analyst.raise_for_status()
role=client.post("/api/roles",headers=admin,json={"name":f"Analyst-{suffix}","description":"Live role verification"}); role.raise_for_status()
client.post(f"/api/roles/{role.json()['id']}/users/{analyst.json()['id']}",headers=admin).raise_for_status()
tables=client.get(f"/api/database-connections/{cid}/tables",headers=admin).json(); invoices=next(table for table in tables if table["name"]=="invoices")
rules={column["id"]:{"can_read":True,"can_filter":True,"can_aggregate":True,"mask_type":"full" if column["name"]=="tenant_code" else None} for column in invoices["columns"]}
permission=client.post("/api/permissions",headers=admin,json={"role_id":role.json()["id"],"table_id":invoices["id"],"can_read":True,"row_filter":{"tenant_code":"demo"},"columns":rules}); permission.raise_for_status()
token=client.post("/api/auth/login",json={"tenant_code":"demo","email":email,"password":password}); token.raise_for_status(); user_headers={"Authorization":"Bearer "+token.json()["access_token"]}
user_conversation=client.post("/api/conversations",headers=user_headers,json={"title":"Role and mask test","database_connection_ids":[cid]}).json()
answer=client.post("/api/chat",headers=user_headers,json={"conversation_id":user_conversation["id"],"message":"Show invoices"}); answer.raise_for_status(); payload=answer.json()
assert payload["intent"]=="database" and "***" in payload["answer"] and "tenant_code = 'demo'" in payload["sql"]["query"]
assert client.get(f"/api/messages/{payload['message_id']}/citations",headers=user_headers).json()
assert client.get(f"/api/messages/{payload['message_id']}/sql",headers=user_headers).json()
print("LIVE_EXTENDED_OK streaming role_permissions masking row_filter citations sql_trace")
