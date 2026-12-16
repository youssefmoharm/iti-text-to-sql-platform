"""Generate a secure local .env without printing secrets to the terminal."""
import argparse, secrets
from pathlib import Path
from cryptography.fernet import Fernet

parser=argparse.ArgumentParser(); parser.add_argument("--force",action="store_true"); parser.add_argument("--ollama",action="store_true"); args=parser.parse_args()
target=Path(".env")
if target.exists() and not args.force: raise SystemExit(".env already exists; use --force to replace it")
values={
 "APP_NAME":"Multi-Tenant Text-to-SQL and Document Chat","ENVIRONMENT":"production",
 "DATABASE_URL":"postgresql+psycopg://platform:platform@postgres:5432/platform",
 "JWT_SECRET":secrets.token_urlsafe(64),"JWT_ALGORITHM":"HS256","ACCESS_TOKEN_EXPIRE_MINUTES":"30","REFRESH_TOKEN_EXPIRE_DAYS":"7",
 "ENCRYPTION_KEY":Fernet.generate_key().decode(),"LLM_BASE_URL":"http://ollama:11434/v1" if args.ollama else "","LLM_API_KEY":"","LLM_MODEL":"llama3.2:3b" if args.ollama else "",
 "EMBEDDING_MODEL":"local-hash","EMBEDDING_BASE_URL":"","EMBEDDING_API_KEY":"","EMBEDDING_DIMENSION":"1024","UPLOAD_DIRECTORY":"storage/uploads","STORAGE_BACKEND":"local","S3_ENDPOINT_URL":"","S3_ACCESS_KEY":"","S3_SECRET_KEY":"","S3_BUCKET":"documents","S3_REGION":"us-east-1","CELERY_BROKER_URL":"redis://redis:6379/0","PROCESS_UPLOADS_ASYNC":"false","MAX_UPLOAD_SIZE_MB":"20","SQL_MAX_ROWS":"200","SQL_TIMEOUT_MS":"10000","CORS_ORIGINS":"[\"http://localhost:8000\"]",
 "DEMO_MODE":"true","DEMO_SOURCE_HOST":"business-db","DEMO_SOURCE_DATABASE":"business","DEMO_SOURCE_USERNAME":"chat_readonly","DEMO_SOURCE_PASSWORD":"readonly_demo_password","DEMO_SOURCE_SCHEMAS":"public"
}
target.write_text("\n".join(f"{k}={v}" for k,v in values.items())+"\n",encoding="utf-8")
print("Created .env with unique JWT and Fernet secrets. The file is git-ignored.")
