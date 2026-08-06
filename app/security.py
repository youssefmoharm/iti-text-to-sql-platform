import base64, hashlib, os
from datetime import datetime, timedelta, timezone
import jwt
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.models import User

password_hash=PasswordHash.recommended(); bearer=HTTPBearer(); settings=get_settings()
def hash_password(value:str)->str: return password_hash.hash(value)
def verify_password(value:str, hashed:str)->bool: return password_hash.verify(value,hashed)
def _token(user:User, kind:str, minutes:int)->str:
    now=datetime.now(timezone.utc); payload={"sub":user.id,"tenant_id":user.tenant_id,"type":kind,"iat":now,"exp":now+timedelta(minutes=minutes),"jti":base64.urlsafe_b64encode(os.urandom(16)).decode()}
    return jwt.encode(payload,settings.jwt_secret,algorithm=settings.jwt_algorithm)
def access_token(user): return _token(user,"access",settings.access_token_expire_minutes)
def refresh_token(user): return _token(user,"refresh",settings.refresh_token_expire_days*1440)
def decode_token(token:str, expected:str="access"):
    try: payload=jwt.decode(token,settings.jwt_secret,algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError: raise HTTPException(401,"Invalid or expired token")
    if payload.get("type")!=expected: raise HTTPException(401,"Wrong token type")
    return payload
def current_user(c:HTTPAuthorizationCredentials=Depends(bearer),db:Session=Depends(get_db)):
    p=decode_token(c.credentials); user=db.get(User,p["sub"])
    if not user or user.status!="active" or user.tenant_id!=p.get("tenant_id"): raise HTTPException(401,"Inactive user")
    return user
def tenant_admin(user:User=Depends(current_user)):
    if not user.is_tenant_admin: raise HTTPException(403,"Tenant administrator required")
    return user
def _fernet():
    key=settings.encryption_key
    if key: return Fernet(key.encode())
    digest=hashlib.sha256(settings.jwt_secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))
def encrypt(value:str)->str: return _fernet().encrypt(value.encode()).decode()
def decrypt(value:str)->str: return _fernet().decrypt(value.encode()).decode()

