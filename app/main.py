import os
import uuid
from pathlib import Path
import logging
import json
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import text
from app.api.demo import router as demo_router
from app.api.routes import router
from app.config import get_settings
from app.database import Base, engine
import app.models

cfg=get_settings()
REQUESTS=Counter("http_requests_total","HTTP requests",["method","path","status"])
LATENCY=Histogram("http_request_duration_seconds","HTTP request latency",["method","path"])
class JsonFormatter(logging.Formatter):
    def format(self,record): return json.dumps({"timestamp":self.formatTime(record),"level":record.levelname,"logger":record.name,"message":record.getMessage()})
handler=logging.StreamHandler(); handler.setFormatter(JsonFormatter()); logging.getLogger().handlers=[handler]; logging.getLogger().setLevel(logging.INFO)
@asynccontextmanager
async def lifespan(app:FastAPI):
    cfg.upload_directory.mkdir(parents=True,exist_ok=True)
    if cfg.environment=="development": Base.metadata.create_all(engine)
    yield
app=FastAPI(title=cfg.app_name,version="1.0.0",description="Secure multi-tenant Text-to-SQL and document RAG API",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=cfg.cors_origins,allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
@app.middleware("http")
async def request_id(request:Request,call_next):
    rid=request.headers.get("X-Request-ID",str(uuid.uuid4())); started=time.perf_counter()
    try: response=await call_next(request)
    except Exception:
        logging.exception("Unhandled request error request_id=%s",rid)
        response=JSONResponse(status_code=500,content={"code":"internal_error","message":"An internal error occurred","request_id":rid})
    response.headers["X-Request-ID"]=rid; response.headers.setdefault("X-Content-Type-Options","nosniff"); response.headers.setdefault("Referrer-Policy","strict-origin-when-cross-origin"); path=request.url.path if request.url.path in {"/health","/ready","/metrics"} else request.scope.get("route").path if request.scope.get("route") else request.url.path; REQUESTS.labels(request.method,path,response.status_code).inc(); LATENCY.labels(request.method,path).observe(time.perf_counter()-started); return response
@app.get("/health",tags=["health"])
def health(): return {"status":"ok"}
@app.get("/ready",tags=["health"])
def ready():
    try:
        with engine.connect() as connection: connection.execute(text("SELECT 1"))
        return {"status":"ready","database":"ok"}
    except Exception: return JSONResponse(status_code=503,content={"status":"not_ready","database":"unavailable"})
@app.get("/metrics",include_in_schema=False)
def metrics(): return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)
app.include_router(router)
app.include_router(demo_router)

# Web frontend. On Vercel, files under public/ are served by the CDN; elsewhere
# (local development, Docker) FastAPI serves them itself.
PUBLIC_DIR=Path(__file__).resolve().parent.parent/"public"
@app.get("/",include_in_schema=False)
def index(): return FileResponse(PUBLIC_DIR/"index.html")
if not os.getenv("VERCEL") and (PUBLIC_DIR/"assets").is_dir():
    app.mount("/assets",StaticFiles(directory=PUBLIC_DIR/"assets"),name="assets")
