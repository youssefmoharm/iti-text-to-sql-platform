import hashlib, json, os, re, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi import APIRouter, Depends, File as UploadField, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select, or_
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.models import *
from app.schemas import *
from app.security import *
from app.services.core import *
from app.services.storage import local_path, remove as remove_object, save_bytes
from app.api.demo import block_demo_viewer, demo_rate_limit, is_demo_viewer

router=APIRouter(prefix="/api"); cfg=get_settings()
def audit(db,user,action,kind=None,rid=None,details=None): db.add(AuditLog(tenant_id=user.tenant_id,user_id=user.id,action=action,resource_type=kind,resource_id=rid,details=details or {}))
def owned(db,model,rid,user):
    obj=db.scalar(select(model).where(model.id==rid,model.tenant_id==user.tenant_id))
    if not obj: raise HTTPException(404,"Resource not found")
    return obj
def conn_dict(c): return ConnectionOut.model_validate(c)

@router.post("/auth/login")
def login(body:Login,db:Session=Depends(get_db)):
    tenant=db.scalar(select(Tenant).where(Tenant.code==body.tenant_code,Tenant.status=="active"))
    user=db.scalar(select(User).where(User.tenant_id==tenant.id,User.email==body.email)) if tenant else None
    if not user or not verify_password(body.password,user.password_hash): raise HTTPException(401,"Invalid credentials")
    a,r=access_token(user),refresh_token(user); db.add(RefreshToken(user_id=user.id,token_hash=hashlib.sha256(r.encode()).hexdigest())); audit(db,user,"auth.login","user",user.id); db.commit()
    return {"access_token":a,"refresh_token":r,"token_type":"bearer"}
@router.post("/auth/refresh")
def refresh(body:Refresh,db:Session=Depends(get_db)):
    p=decode_token(body.refresh_token,"refresh"); h=hashlib.sha256(body.refresh_token.encode()).hexdigest(); record=db.scalar(select(RefreshToken).where(RefreshToken.token_hash==h,RefreshToken.revoked==False))
    user=db.get(User,p["sub"])
    if not record or not user: raise HTTPException(401,"Refresh token revoked")
    record.revoked=True; a,r=access_token(user),refresh_token(user); db.add(RefreshToken(user_id=user.id,token_hash=hashlib.sha256(r.encode()).hexdigest())); db.commit(); return {"access_token":a,"refresh_token":r,"token_type":"bearer"}
@router.get("/auth/me")
def me(user:User=Depends(current_user)): return {"id":user.id,"tenant_id":user.tenant_id,"email":user.email,"full_name":user.full_name,"is_tenant_admin":user.is_tenant_admin}
@router.post("/users")
def create_user(body:UserIn,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    if db.scalar(select(User).where(User.tenant_id==user.tenant_id,User.email==body.email)): raise HTTPException(409,"User already exists")
    created=User(tenant_id=user.tenant_id,email=body.email,full_name=body.full_name,password_hash=hash_password(body.password),is_tenant_admin=body.is_tenant_admin); db.add(created); audit(db,user,"user.create","user",created.id); db.commit(); db.refresh(created); return {"id":created.id,"email":created.email,"full_name":created.full_name,"is_tenant_admin":created.is_tenant_admin}
@router.get("/users")
def list_users(user:User=Depends(tenant_admin),db:Session=Depends(get_db)): return [{"id":x.id,"email":x.email,"full_name":x.full_name,"is_tenant_admin":x.is_tenant_admin} for x in db.scalars(select(User).where(User.tenant_id==user.tenant_id))]
@router.post("/roles")
def create_role(body:RoleIn,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    role=Role(tenant_id=user.tenant_id,**body.model_dump()); db.add(role); audit(db,user,"role.create","role",role.id); db.commit(); db.refresh(role); return role
@router.get("/roles")
def list_roles(user:User=Depends(tenant_admin),db:Session=Depends(get_db)): return list(db.scalars(select(Role).where(Role.tenant_id==user.tenant_id)))
@router.post("/roles/{rid}/users/{uid}")
def assign_role(rid:str,uid:str,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    role=owned(db,Role,rid,user); target=owned(db,User,uid,user)
    if not db.get(UserRole,{"user_id":target.id,"role_id":role.id}): db.add(UserRole(user_id=target.id,role_id=role.id))
    audit(db,user,"role.assign","role",role.id,{"user_id":target.id}); db.commit(); return {"status":"assigned"}

@router.post("/database-connections",response_model=ConnectionOut)
def create_connection(body:ConnectionIn,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    if body.database_type!="postgresql": raise HTTPException(422,"This release supports PostgreSQL connections")
    c=DatabaseConnection(tenant_id=user.tenant_id,created_by=user.id,encrypted_password=encrypt(body.password),**body.model_dump(exclude={"password"})); db.add(c); audit(db,user,"connection.create","database_connection",c.id); db.commit(); db.refresh(c); return c
@router.get("/database-connections",response_model=list[ConnectionOut])
def list_connections(user:User=Depends(current_user),db:Session=Depends(get_db)): return list(db.scalars(select(DatabaseConnection).where(DatabaseConnection.tenant_id==user.tenant_id,DatabaseConnection.is_active==True)))
@router.get("/database-connections/{rid}",response_model=ConnectionOut)
def get_connection(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): return owned(db,DatabaseConnection,rid,user)
@router.put("/database-connections/{rid}",response_model=ConnectionOut)
def update_connection(rid:str,body:ConnectionIn,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    c=owned(db,DatabaseConnection,rid,user)
    for k,v in body.model_dump(exclude={"password"}).items(): setattr(c,k,v)
    c.encrypted_password=encrypt(body.password); audit(db,user,"connection.update","database_connection",rid); db.commit(); return c
@router.delete("/database-connections/{rid}")
def remove_connection(rid:str,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    c=owned(db,DatabaseConnection,rid,user); c.is_active=False; audit(db,user,"connection.delete","database_connection",rid); db.commit(); return {"status":"deleted"}
@router.post("/database-connections/{rid}/test")
def test_db(rid:str,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    c=owned(db,DatabaseConnection,rid,user)
    try: info=test_connection(c); c.status="active"; c.last_test_message="Connection successful"; result={"ok":True,"database":info[0],"user":info[1]}
    except Exception as e: c.status="failed"; c.last_test_message=str(e)[:500]; result={"ok":False,"message":"Connection failed"}
    audit(db,user,"connection.test","database_connection",rid,{"ok":result["ok"]}); db.commit(); return result
def sync_connection_schema(db,c):
    """Discover the live schema of a source database and replace the cached copy."""
    discovered=discover(c); rows=discovered["columns"] if isinstance(discovered,dict) else discovered; keys=discovered.get("keys",[]) if isinstance(discovered,dict) else []
    rid=c.id; tenant_id=c.tenant_id
    db.execute(delete(DatabaseSchema).where(DatabaseSchema.connection_id==rid)); db.flush(); cache={}; tables={}
    for schema,table,kind,column,dtype,pos,nullable in rows:
        s=cache.get(schema)
        if not s: s=DatabaseSchema(tenant_id=tenant_id,connection_id=rid,schema_name=schema); db.add(s); db.flush(); cache[schema]=s
        key=(schema,table); t=tables.get(key)
        if not t: t=DatabaseTable(tenant_id=tenant_id,connection_id=rid,schema_id=s.id,table_name=table,table_type=kind.lower()); db.add(t); db.flush(); tables[key]=t
        db.add(DatabaseColumn(tenant_id=tenant_id,table_id=t.id,column_name=column,data_type=dtype,ordinal_position=pos,is_nullable=nullable=="YES"))
    db.flush()
    for schema,table,column,kind,ref_schema,ref_table,ref_column in keys:
        t=tables.get((schema,table))
        col=db.scalar(select(DatabaseColumn).where(DatabaseColumn.table_id==t.id,DatabaseColumn.column_name==column)) if t else None
        if col:
            col.is_primary_key=kind=="PRIMARY KEY"; col.is_foreign_key=kind=="FOREIGN KEY"; col.referenced_schema=ref_schema if col.is_foreign_key else None; col.referenced_table=ref_table if col.is_foreign_key else None; col.referenced_column=ref_column if col.is_foreign_key else None
            if col.is_primary_key and column not in t.primary_key_columns: t.primary_key_columns=[*t.primary_key_columns,column]
    c.schema_sync_status="completed"; db.flush(); return {"schemas":len(cache),"tables":len(tables),"columns":len(rows)}
@router.post("/database-connections/{rid}/sync-schema")
def sync_schema(rid:str,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    c=owned(db,DatabaseConnection,rid,user)
    try: result=sync_connection_schema(db,c)
    except Exception:
        db.rollback(); c=owned(db,DatabaseConnection,rid,user); c.schema_sync_status="failed"; db.commit(); raise HTTPException(400,"Schema discovery failed")
    audit(db,user,"schema.sync","database_connection",rid,{"tables":result["tables"]}); db.commit(); return result
@router.get("/database-connections/{rid}/schemas")
def schemas_list(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): owned(db,DatabaseConnection,rid,user); return list(db.scalars(select(DatabaseSchema).where(DatabaseSchema.connection_id==rid)))
@router.get("/database-connections/{rid}/tables")
def tables_list(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)):
    owned(db,DatabaseConnection,rid,user); out=[]
    visible=None if user.is_tenant_admin else allowed_schema(db,user,rid)[0]  # non-admins only see permitted columns
    for t in db.scalars(select(DatabaseTable).where(DatabaseTable.connection_id==rid)):
        if visible is not None and t.table_name not in visible: continue
        cols=[c for c in db.scalars(select(DatabaseColumn).where(DatabaseColumn.table_id==t.id).order_by(DatabaseColumn.ordinal_position)) if visible is None or c.column_name in visible[t.table_name]]; out.append({"id":t.id,"name":t.table_name,"columns":[{"id":c.id,"name":c.column_name,"type":c.data_type,"primary_key":c.is_primary_key,"references":f"{c.referenced_table}.{c.referenced_column}" if c.is_foreign_key else None} for c in cols]})
    return out
@router.post("/permissions")
def create_permission(body:PermissionIn,user:User=Depends(tenant_admin),db:Session=Depends(get_db)):
    t=owned(db,DatabaseTable,body.table_id,user)
    if bool(body.user_id)==bool(body.role_id): raise HTTPException(422,"Specify exactly one user or role")
    if body.user_id and not db.scalar(select(User).where(User.id==body.user_id,User.tenant_id==user.tenant_id)): raise HTTPException(422,"Permission user is outside this tenant")
    if body.role_id and not db.scalar(select(Role).where(Role.id==body.role_id,Role.tenant_id==user.tenant_id)): raise HTTPException(422,"Permission role is outside this tenant")
    p=TablePermission(tenant_id=user.tenant_id,user_id=body.user_id,role_id=body.role_id,connection_id=t.connection_id,table_id=t.id,can_read=body.can_read,row_filter=body.row_filter); db.add(p); db.flush()
    cols={c.id:c for c in db.scalars(select(DatabaseColumn).where(DatabaseColumn.table_id==t.id))}
    for cid,rules in body.columns.items():
        if cid not in cols: raise HTTPException(422,"Column is not part of table")
        db.add(ColumnPermission(table_permission_id=p.id,column_id=cid,**rules))
    audit(db,user,"permission.create","table_permission",p.id); db.commit(); return {"id":p.id}

@router.post("/knowledge-bases")
def create_kb(body:KnowledgeBaseIn,user:User=Depends(block_demo_viewer),db:Session=Depends(get_db)):
    kb=KnowledgeBase(tenant_id=user.tenant_id,created_by=user.id,embedding_model=cfg.embedding_model or "local-hash",**body.model_dump()); db.add(kb); audit(db,user,"knowledge_base.create","knowledge_base",kb.id); db.commit(); db.refresh(kb); return kb
@router.get("/knowledge-bases")
def list_kb(user:User=Depends(current_user),db:Session=Depends(get_db)): return list(db.scalars(select(KnowledgeBase).where(KnowledgeBase.tenant_id==user.tenant_id)))
def process_file(db,f):
    try:
        f.processing_status="processing"; db.commit(); units=extract(local_path(f.storage_path),f.extension); kb=db.get(KnowledgeBase,f.knowledge_base_id); conf=kb.chunking_config or {}; parts=chunks(units,conf.get("size",700),conf.get("overlap",100)); db.execute(delete(DocumentChunk).where(DocumentChunk.file_id==f.id))
        for i,(content,page,section) in enumerate(parts): db.add(DocumentChunk(tenant_id=f.tenant_id,knowledge_base_id=f.knowledge_base_id,file_id=f.id,chunk_index=i,content=content,content_hash=hashlib.sha256(content.encode()).hexdigest(),page_number=page,section_title=section,token_count=len(content.split()),embedding=embedding(content)))
        f.page_count=len(units); f.extracted_text_length=sum(len(x[0]) for x in units); f.processing_status="completed"; f.processing_error=None; db.commit()
    except Exception as e: f.processing_status="failed"; f.processing_error=str(e)[:1000]; db.commit(); raise
@router.post("/files/upload")
def upload_file(knowledge_base_id:str=Form(...),file:UploadFile=UploadField(...),user:User=Depends(block_demo_viewer),db:Session=Depends(get_db)):
    kb=owned(db,KnowledgeBase,knowledge_base_id,user); ext=Path(file.filename or "").suffix.lower(); allowed={".pdf",".docx",".xlsx",".csv",".txt"}; mime={".pdf":{"application/pdf"},".docx":{"application/vnd.openxmlformats-officedocument.wordprocessingml.document","application/octet-stream"},".xlsx":{"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","application/octet-stream"},".csv":{"text/csv","application/csv","application/vnd.ms-excel","text/plain"},".txt":{"text/plain"}}
    if ext not in allowed: raise HTTPException(415,"Unsupported file type")
    if file.content_type and file.content_type not in mime[ext]: raise HTTPException(415,"File MIME type does not match its extension")
    data=file.file.read(cfg.max_upload_size_mb*1024*1024+1)
    if not data or len(data)>cfg.max_upload_size_mb*1024*1024: raise HTTPException(413,"File is empty or too large")
    name=f"{uuid.uuid4()}{ext}"; uri=save_bytes(user.tenant_id,name,data)
    f=File(tenant_id=user.tenant_id,knowledge_base_id=kb.id,uploaded_by=user.id,original_name=Path(file.filename).name,stored_name=name,storage_path=uri,mime_type=file.content_type,extension=ext,file_size_bytes=len(data),checksum=hashlib.sha256(data).hexdigest()); db.add(f); audit(db,user,"file.upload","file",f.id); db.commit(); db.refresh(f)
    if cfg.process_uploads_async:
        from app.worker import process_document
        process_document.delay(f.id); return {"id":f.id,"status":"pending","chunks":0}
    try: process_file(db,f)
    except Exception: raise HTTPException(422,"File processing failed")
    return {"id":f.id,"status":f.processing_status,"chunks":db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.file_id==f.id))}
@router.get("/files")
def files_list(user:User=Depends(current_user),db:Session=Depends(get_db)): return list(db.scalars(select(File).where(File.tenant_id==user.tenant_id)))
@router.get("/files/{rid}")
def get_file(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): return owned(db,File,rid,user)
@router.delete("/files/{rid}")
def delete_file(rid:str,user:User=Depends(block_demo_viewer),db:Session=Depends(get_db)):
    f=owned(db,File,rid,user); remove_object(f.storage_path); db.delete(f); audit(db,user,"file.delete","file",rid); db.commit(); return {"status":"deleted"}
@router.post("/files/{rid}/reprocess")
def reprocess(rid:str,user:User=Depends(block_demo_viewer),db:Session=Depends(get_db)):
    f=owned(db,File,rid,user)
    try: process_file(db,f)
    except Exception: raise HTTPException(422,"File processing failed")
    return {"status":f.processing_status}
@router.post("/knowledge-bases/{rid}/files")
def attach_file(rid:str,file_id:str,user:User=Depends(block_demo_viewer),db:Session=Depends(get_db)): kb=owned(db,KnowledgeBase,rid,user); f=owned(db,File,file_id,user); f.knowledge_base_id=kb.id; db.commit(); return {"status":"attached"}

@router.post("/conversations")
def create_conversation(body:ConversationIn,user:User=Depends(current_user),db:Session=Depends(get_db)):
    c=Conversation(tenant_id=user.tenant_id,user_id=user.id,title=body.title,active_connection_ids=body.database_connection_ids,active_knowledge_base_ids=body.knowledge_base_ids); db.add(c); db.commit(); db.refresh(c); return c
@router.get("/conversations")
def list_conversations(user:User=Depends(current_user),db:Session=Depends(get_db)):
    if is_demo_viewer(user): return []  # public visitors share one viewer account
    return list(db.scalars(select(Conversation).where(Conversation.tenant_id==user.tenant_id,Conversation.user_id==user.id)))
@router.get("/conversations/{rid}")
def get_conversation(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): c=owned(db,Conversation,rid,user); return {"conversation":c,"messages":list(db.scalars(select(Message).where(Message.conversation_id==rid).order_by(Message.created_at)))}
@router.delete("/conversations/{rid}")
def delete_conversation(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): c=owned(db,Conversation,rid,user); db.delete(c); db.commit(); return {"status":"deleted"}

def allowed_schema(db,user,cid):
    tables=list(db.scalars(select(DatabaseTable).where(DatabaseTable.connection_id==cid,DatabaseTable.tenant_id==user.tenant_id,DatabaseTable.is_enabled==True))); schema={}; filters={}; masks={}; column_rules={}; role_ids=list(db.scalars(select(UserRole.role_id).where(UserRole.user_id==user.id)))
    for t in tables:
        subject=or_(TablePermission.user_id==user.id,TablePermission.role_id.in_(role_ids)) if role_ids else TablePermission.user_id==user.id
        perms=list(db.scalars(select(TablePermission).where(TablePermission.table_id==t.id,TablePermission.tenant_id==user.tenant_id,subject,TablePermission.can_read==True)))
        if not user.is_tenant_admin and not perms: continue
        cols=list(db.scalars(select(DatabaseColumn).where(DatabaseColumn.table_id==t.id,DatabaseColumn.is_sensitive==False).order_by(DatabaseColumn.ordinal_position)))
        if perms:
            cp=list(db.scalars(select(ColumnPermission).where(ColumnPermission.table_permission_id.in_([p.id for p in perms]),ColumnPermission.can_read==True))); ids={x.column_id for x in cp}; cols=[c for c in cols if c.id in ids]; filters[t.table_name]={k:v for p in perms for k,v in (p.row_filter or {}).items()}; by_id={c.id:c.column_name for c in cols}; masks.setdefault(t.table_name,{}).update({by_id[x.column_id]:x.mask_type for x in cp if x.mask_type and x.column_id in by_id})
            column_rules[t.table_name]={by_id[x.column_id]:{"can_filter":x.can_filter,"can_aggregate":x.can_aggregate} for x in cp if x.column_id in by_id}
        schema[t.table_name]=[c.column_name for c in cols]
    return schema,filters,masks,column_rules
def column_types(db,cid):
    types={}
    for table,column,kind in db.execute(select(DatabaseTable.table_name,DatabaseColumn.column_name,DatabaseColumn.data_type).join(DatabaseColumn,DatabaseColumn.table_id==DatabaseTable.id).where(DatabaseTable.connection_id==cid)): types.setdefault(table,{})[column]=kind
    return types
def mask_rows(rows,masks):
    """masks maps output column names to a mask kind. Matching ignores case, because Postgres
    folds unquoted aliases to lower case while the parsed query keeps the original spelling."""
    kinds={name.lower():kind for name,kind in masks.items()}
    for row in rows:
        for column in list(row):
            # execute() renames a repeated output column to name_2, which must stay masked.
            kind=kinds.get(column.lower()) or kinds.get(re.sub(r"_\d+$","",column.lower()))
            if not kind or row[column] is None: continue
            value=str(row[column]); row[column]="***" if kind=="full" else ((value[:2]+"***"+value[-2:]) if kind=="partial" and len(value)>4 else "***")
    return rows
def grounded_fallback(question,rows,passages):
    """Readable answer built only from approved evidence when no LLM is configured."""
    parts=[]
    if rows is not None: parts.append(summarize_rows(rows))
    if passages:
        name,page,content=passages[0]; where=f"{name}, page {page}" if page else name
        parts.append(f"From {where}: {best_passage(question,content)}")
    return "\n\n".join(parts) or "No approved evidence was found for this question."
def chat_run(body,user,db):
    started=time.perf_counter(); conv=owned(db,Conversation,body.conversation_id,user); cids=body.database_connection_ids or conv.active_connection_ids; kids=body.knowledge_base_ids or conv.active_knowledge_base_ids; history=list(db.scalars(select(Message).where(Message.conversation_id==conv.id,Message.tenant_id==user.tenant_id).order_by(Message.created_at.desc()).limit(6))); history_messages=[{"role":x.role,"content":x.content} for x in reversed(history)]
    for cid in cids: owned(db,DatabaseConnection,cid,user)
    for kid in kids: owned(db,KnowledgeBase,kid,user)
    intent=classify(body.message,bool(cids),bool(kids)); db.add(Message(tenant_id=user.tenant_id,conversation_id=conv.id,role="user",content=body.message,detected_intent=intent,selected_sources=cids+kids)); db.flush(); sql_payload=None; citations=[]; evidence=[]; passages=[]; db_rows=None; db_future=None; pool=None; sql_engine=None; sql_model=None
    if intent in {"database","hybrid"}:
        if not cids: raise HTTPException(422,"A database connection is required")
        c=owned(db,DatabaseConnection,cids[0],user); schema,filters,masks,column_rules=allowed_schema(db,user,c.id); raw=""
        description=describe_schema(c,schema,column_types(db,c.id),filters,masks,column_rules) if cfg.llm_base_url and cfg.llm_model else None
        try: raw,sql_engine=generate_sql(body.message,schema,description); sql_model=answered_by.get() if sql_engine=="model" else None; normalized,tables,output_masks=validate_sql(raw,schema,filters,column_rules=column_rules,masked=masks)
        except Exception as e:
            q=QueryExecution(tenant_id=user.tenant_id,conversation_id=conv.id,connection_id=c.id,generated_sql=raw or "generation_failed",query_type="select",validation_status="rejected",validation_errors=[str(e)[:500]],applied_row_filters=filters,referenced_tables=[],referenced_columns=[],execution_status="blocked"); db.add(q); audit(db,user,"sql.rejected","query_execution",q.id,{"reason":str(e)[:200]}); db.commit(); raise HTTPException(400,"Generated SQL was rejected by security validation")
        q=QueryExecution(tenant_id=user.tenant_id,conversation_id=conv.id,connection_id=c.id,generated_sql=raw,normalized_sql=normalized,query_type="select",validation_status="approved",applied_row_filters=filters,referenced_tables=tables,referenced_columns=[]); db.add(q); db.flush()
        if intent=="hybrid": pool=ThreadPoolExecutor(max_workers=1); db_future=pool.submit(execute,c,normalized)
        else:
            try: rows,elapsed=execute(c,normalized); rows=mask_rows(rows,output_masks); q.execution_status="completed"; q.execution_time_ms=elapsed; q.returned_row_count=len(rows); q.result_preview=rows; evidence.append(f"Database result: {json.dumps(rows,default=str)}"); sql_payload={"query_execution_id":q.id,"query":normalized,"row_count":len(rows),"columns":list(rows[0].keys()) if rows else [],"rows":rows[:50],"row_filters":{t:filters[t] for t in tables if t in filters}}; db_rows=rows; citations.append(("database",None,None,q.id,", ".join(tables),None,1.0))
            except Exception as e: q.execution_status="failed"; q.error_message=str(e)[:500]; audit(db,user,"sql.execution_failed","query_execution",q.id); db.commit(); raise HTTPException(400,"Validated query execution failed")
    if intent in {"document","hybrid"}:
        query_vec=embedding(body.message)
        if kids and db.bind.dialect.name=="postgresql":
            candidates=list(db.scalars(select(DocumentChunk).where(DocumentChunk.tenant_id==user.tenant_id,DocumentChunk.knowledge_base_id.in_(kids)).order_by(DocumentChunk.embedding.cosine_distance(query_vec)).limit(3)))
            ranked=[(similarity(query_vec,x.embedding),x) for x in candidates]
        else:
            candidates=list(db.scalars(select(DocumentChunk).where(DocumentChunk.tenant_id==user.tenant_id,DocumentChunk.knowledge_base_id.in_(kids)))) if kids else []
            ranked=sorted(((similarity(query_vec,x.embedding),x) for x in candidates),key=lambda x:x[0],reverse=True)[:3]
        for score,ch in ranked:
            f=db.get(File,ch.file_id); passages.append((f.original_name,ch.page_number,ch.content)); evidence.append(f"Document {f.original_name}, page {ch.page_number}: {ch.content}"); citations.append(("document",f.id,ch.id,None,f.original_name,ch.page_number,score))
    if db_future:
        try:
            rows,elapsed=db_future.result(); rows=mask_rows(rows,output_masks); q.execution_status="completed"; q.execution_time_ms=elapsed; q.returned_row_count=len(rows); q.result_preview=rows; evidence.insert(0,f"Database result: {json.dumps(rows,default=str)}"); sql_payload={"query_execution_id":q.id,"query":normalized,"row_count":len(rows),"columns":list(rows[0].keys()) if rows else [],"rows":rows[:50],"row_filters":{t:filters[t] for t in tables if t in filters}}; db_rows=rows; citations.insert(0,("database",None,None,q.id,", ".join(tables),None,1.0))
        except Exception as e: q.execution_status="failed"; q.error_message=str(e)[:500]; audit(db,user,"sql.execution_failed","query_execution",q.id); db.commit(); raise HTTPException(400,"Validated query execution failed")
        finally: pool.shutdown(wait=False)
    if intent=="general": answer=safe_llm(history_messages+[{"role":"user","content":body.message}]); answer_engine="model" if answer else "rules"; answer=answer or "Hello. Select a database connection or knowledge base and ask a question about it."
    elif intent=="clarification": answer="Please clarify the time period, metric, and source you want me to use."; answer_engine="rules"
    else:
        prompt="Answer the question using only this approved evidence. Be concise. State the numbers from the evidence. If the database result is an empty list, say that no matching rows were found.\n"+"\n".join(evidence)+"\nQuestion: "+body.message; answer=safe_llm([{"role":"system","content":"You create grounded answers from approved evidence only. Answer only the latest question."},{"role":"user","content":prompt}]); answer_engine="model" if answer else "rules"; answer=answer or grounded_fallback(body.message,db_rows,passages)
    used_model=sql_model or (answered_by.get() if answer_engine=="model" else None)
    msg=Message(tenant_id=user.tenant_id,conversation_id=conv.id,role="assistant",content=answer,structured_content={"sql":sql_payload},detected_intent=intent,selected_sources=["database"]*(intent in {"database","hybrid"})+["documents"]*(intent in {"document","hybrid"}),model_name=used_model or "rule-based",latency_ms=int((time.perf_counter()-started)*1000)); db.add(msg); db.flush()
    if sql_payload: q.message_id=msg.id
    for typ,fid,chid,qid,title,page,score in citations: db.add(MessageCitation(tenant_id=user.tenant_id,message_id=msg.id,citation_type=typ,file_id=fid,chunk_id=chid,query_execution_id=qid,title=title,source_reference=title,page_number=page,relevance_score=score))
    audit(db,user,"chat.complete","message",msg.id,{"intent":intent}); db.commit(); return {"message_id":msg.id,"answer":answer,"intent":intent,"sources_used":msg.selected_sources,"sql":sql_payload,"citations":[{"type":x[0],"title":x[4],"page":x[5],"score":round(x[6],3) if x[6] is not None else None} for x in citations],"model":msg.model_name,"engine":{"sql":sql_engine,"answer":answer_engine},"latency_ms":msg.latency_ms}
@router.post("/chat",dependencies=[Depends(demo_rate_limit)])
def chat(body:ChatIn,user:User=Depends(current_user),db:Session=Depends(get_db)): return chat_run(body,user,db)
@router.post("/chat/stream",dependencies=[Depends(demo_rate_limit)])
def chat_stream(body:ChatIn,user:User=Depends(current_user),db:Session=Depends(get_db)):
    result=chat_run(body,user,db)
    def events():
        yield "event: status\ndata: {\"status\":\"processing\"}\n\n"
        for word in result["answer"].split(" "): yield f"event: answer_delta\ndata: {json.dumps({'text':word+' '})}\n\n"
        yield f"event: completed\ndata: {json.dumps(result)}\n\n"
    return StreamingResponse(events(),media_type="text/event-stream")
@router.get("/messages/{rid}/citations")
def message_citations(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): owned(db,Message,rid,user); return list(db.scalars(select(MessageCitation).where(MessageCitation.message_id==rid,MessageCitation.tenant_id==user.tenant_id)))
@router.get("/messages/{rid}/sql")
def message_sql(rid:str,user:User=Depends(current_user),db:Session=Depends(get_db)): owned(db,Message,rid,user); return list(db.scalars(select(QueryExecution).where(QueryExecution.message_id==rid,QueryExecution.tenant_id==user.tenant_id)))
