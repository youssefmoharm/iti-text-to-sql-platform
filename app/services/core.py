import csv, hashlib, io, json, math, re, time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import httpx, psycopg, sqlglot
from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlglot import exp
from app.config import get_settings
from app.models import DatabaseConnection
from app.security import decrypt

settings=get_settings()
class UnsafeSQL(ValueError): pass
class ResultTooLarge(ValueError): pass
def pg_kwargs(c:DatabaseConnection):
    return {"host":c.host,"port":c.port,"dbname":c.database_name,"user":c.username,"password":decrypt(c.encrypted_password),"sslmode":"require" if c.ssl_enabled else "prefer","connect_timeout":5}
def test_connection(c):
    with psycopg.connect(**pg_kwargs(c)) as conn:
        with conn.cursor() as cur: cur.execute("SELECT current_database(), current_user"); return cur.fetchone()
def discover(c):
    q="""SELECT c.table_schema,c.table_name,t.table_type,c.column_name,c.data_type,c.ordinal_position,c.is_nullable
    FROM information_schema.columns c JOIN information_schema.tables t USING(table_schema,table_name)
    WHERE c.table_schema NOT IN ('pg_catalog','information_schema') ORDER BY 1,2,6"""
    key_q="""SELECT tc.table_schema,tc.table_name,kcu.column_name,tc.constraint_type,
    ccu.table_schema,ccu.table_name,ccu.column_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu ON tc.constraint_name=kcu.constraint_name AND tc.table_schema=kcu.table_schema
    LEFT JOIN information_schema.constraint_column_usage ccu ON tc.constraint_name=ccu.constraint_name AND tc.table_schema=ccu.table_schema
    WHERE tc.constraint_type IN ('PRIMARY KEY','FOREIGN KEY') AND tc.table_schema NOT IN ('pg_catalog','information_schema')"""
    with psycopg.connect(**pg_kwargs(c)) as conn:
        with conn.cursor() as cur:
            cur.execute(q); columns=cur.fetchall(); cur.execute(key_q); keys=cur.fetchall(); return {"columns":columns,"keys":keys}
def _column_sources(col,aliases,allowed):
    if col.table:
        source=aliases.get(col.table,col.table)
        return [source] if source in allowed and col.name in allowed[source] else []
    return [table for table,columns in allowed.items() if col.name in columns]
def referenced_columns(sql:str):
    tree=sqlglot.parse_one(sql,read="postgres"); aliases={t.alias_or_name:t.name for t in tree.find_all(exp.Table)}; tables={t.name for t in tree.find_all(exp.Table)}; refs=set()
    for col in tree.find_all(exp.Column):
        source=aliases.get(col.table,col.table) if col.table else None
        refs.add(f"{source}.{col.name}" if source else col.name)
    return sorted(refs)
def redact_sensitive_literals(sql:str,sensitive_columns:set[str]):
    if not sensitive_columns: return sql
    tree=sqlglot.parse_one(sql,read="postgres")
    for comparison in tree.find_all(exp.Binary):
        left,right=comparison.args.get("this"),comparison.args.get("expression")
        if isinstance(left,exp.Column) and left.name in sensitive_columns and isinstance(right,exp.Literal): comparison.set("expression",exp.Literal.string("***"))
        if isinstance(right,exp.Column) and right.name in sensitive_columns and isinstance(left,exp.Literal): comparison.set("this",exp.Literal.string("***"))
    return tree.sql(dialect="postgres")
def validate_sql(sql:str, allowed:dict, row_filters:dict|None=None, max_rows:int|None=None, column_rules:dict|None=None):
    if "--" in sql or "/*" in sql or "*/" in sql: raise UnsafeSQL("SQL comments are forbidden")
    try: statements=sqlglot.parse(sql,read="postgres")
    except Exception as e: raise UnsafeSQL(f"Invalid SQL: {e}")
    if len(statements)!=1: raise UnsafeSQL("Exactly one SQL statement is required")
    tree=statements[0]
    if not isinstance(tree,(exp.Select,exp.Union,exp.Subquery)) and not tree.find(exp.Select): raise UnsafeSQL("Only read-only SELECT/WITH queries are allowed")
    forbidden=(exp.Insert,exp.Update,exp.Delete,exp.Create,exp.Drop,exp.Alter,exp.Command,exp.Merge)
    if any(tree.find(x) for x in forbidden): raise UnsafeSQL("Destructive or administrative SQL is forbidden")
    tables={t.name for t in tree.find_all(exp.Table)}
    if any((t.db or "").lower() in {"pg_catalog","information_schema"} for t in tree.find_all(exp.Table)): raise UnsafeSQL("System schemas are forbidden")
    missing=tables-set(allowed)
    if missing: raise UnsafeSQL(f"Unauthorized tables: {sorted(missing)}")
    stars=list(tree.find_all(exp.Star))
    if any(not isinstance(star.parent,exp.Count) for star in stars): raise UnsafeSQL("Wildcard columns are forbidden; select permitted columns explicitly")
    aliases={t.alias_or_name:t.name for t in tree.find_all(exp.Table)}
    # Resolve unqualified columns only against tables this query actually uses;
    # otherwise a column name shared with any other permitted table looked ambiguous.
    in_query={t:cols for t,cols in allowed.items() if t in tables}
    rules=column_rules or {}
    for col in tree.find_all(exp.Column):
        sources=_column_sources(col,aliases,in_query)
        if not sources: raise UnsafeSQL(f"Unauthorized column: {col.sql()}")
        if len(sources)>1 and not col.table: raise UnsafeSQL(f"Ambiguous unqualified column: {col.name}")
        for source in sources:
            policy=rules.get(source,{}).get(col.name,{"can_filter":True,"can_aggregate":True})
            if col.find_ancestor(exp.Where,exp.Having,exp.Join) and not policy.get("can_filter",True): raise UnsafeSQL(f"Column cannot be used for filtering: {source}.{col.name}")
            if col.find_ancestor(exp.AggFunc) and not policy.get("can_aggregate",True): raise UnsafeSQL(f"Column cannot be aggregated: {source}.{col.name}")
    dangerous={"pg_read_file","pg_read_binary_file","pg_ls_dir","pg_stat_file","lo_import","lo_export","lo_get","dblink","pg_sleep","current_setting","set_config",
               "query_to_xml","query_to_xml_and_xmlschema","cursor_to_xml","table_to_xml","database_to_xml","schema_to_xml","pg_terminate_backend","pg_cancel_backend"}
    used={f.name.lower() for f in tree.find_all(exp.Func) if getattr(f,"name",None)}
    if used & dangerous: raise UnsafeSQL(f"Administrative functions are forbidden: {sorted(used & dangerous)}")
    # Functions sqlglot does not recognise (exp.Anonymous) are rejected unless explicitly
    # allowed: several Postgres functions (e.g. query_to_xml) run a SQL *string* that would
    # bypass every table, column and row-filter check above.
    safe_anonymous={"date_part","to_char","initcap","split_part","age","nullif","greatest","least"}
    unknown={f.name.lower() for f in tree.find_all(exp.Anonymous)}-safe_anonymous
    if unknown: raise UnsafeSQL(f"Functions not on the allowlist: {sorted(unknown)}")
    filters=row_filters or {}
    for table, values in filters.items():
        for column in values:
            if table in tables and column not in allowed.get(table,[]): raise UnsafeSQL(f"Invalid row-filter column: {table}.{column}")
    # Inject each mandatory row filter into the SELECT that directly reads the table,
    # using that SELECT's alias. Adding it only to the outermost query let UNION
    # branches and subqueries read other tenants' rows (or broke aliased joins).
    for table_node in list(tree.find_all(exp.Table)):
        values=filters.get(table_node.name)
        if not values: continue
        scope=table_node.find_ancestor(exp.Select)
        if scope is None: raise UnsafeSQL(f"Cannot apply row filter for {table_node.name}")
        ref=table_node.alias_or_name
        for column,value in values.items():
            scope.where(exp.EQ(this=exp.column(column,table=ref),expression=exp.convert(value)),copy=False)
    limit=max_rows or settings.sql_max_rows
    if not tree.args.get("limit"): tree=tree.limit(limit)
    else:
        try:
            if int(tree.args["limit"].expression.name)>limit: tree.set("limit",exp.Limit(expression=exp.Literal.number(limit)))
        except Exception: tree.set("limit",exp.Limit(expression=exp.Literal.number(limit)))
    return tree.sql(dialect="postgres"),sorted(tables)
def execute(c,sql):
    start=time.perf_counter()
    with psycopg.connect(**pg_kwargs(c)) as conn:
        conn.read_only=True
        with conn.cursor() as cur:
            cur.execute(f"SET LOCAL statement_timeout = {int(settings.sql_timeout_ms)}")
            cur.execute(sql); names=[d.name for d in cur.description]
            def safe(value):
                if isinstance(value,Decimal): return float(value)
                if isinstance(value,(date,datetime)): return value.isoformat()
                if isinstance(value,(bytes,bytearray,memoryview)): return bytes(value).hex()
                return value
            rows=[]; result_bytes=2
            for record in cur.fetchmany(settings.sql_max_rows):
                row={name:safe(value) for name,value in zip(names,record)}; result_bytes+=len(json.dumps(row,default=str,separators=(",",":")).encode("utf-8"))+1
                if result_bytes>settings.sql_max_result_bytes: raise ResultTooLarge("Query result exceeded the configured byte limit")
                rows.append(row)
    return rows,int((time.perf_counter()-start)*1000)
def extract(path:Path,extension:str):
    units=[]
    if extension==".pdf":
        reader=PdfReader(path)
        units=[(p.extract_text() or "",i+1,None) for i,p in enumerate(reader.pages)]
    elif extension==".docx":
        doc=Document(path); units=[("\n".join(p.text for p in doc.paragraphs),None,None)]
    elif extension==".txt": units=[(path.read_text(encoding="utf-8",errors="replace"),None,None)]
    elif extension==".csv": units=[("\n".join(", ".join(r) for r in csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig",errors="replace")))),None,"CSV")]
    elif extension==".xlsx":
        wb=load_workbook(path,read_only=True,data_only=True)
        for ws in wb.worksheets: units.append(("\n".join(" | ".join("" if v is None else str(v) for v in r) for r in ws.iter_rows(values_only=True)),None,ws.title))
    else: raise ValueError("Unsupported extension")
    return units
def chunks(units,size=700,overlap=100):
    out=[]
    for text,page,section in units:
        words=text.split(); step=max(1,size-overlap)
        for i in range(0,len(words),step):
            part=" ".join(words[i:i+size])
            if part: out.append((part,page,section))
            if i+size>=len(words): break
    return out
def local_embedding(text,dim=None):
    dim=dim or settings.embedding_dimension
    vec=[0.0]*dim
    for token in re.findall(r"\w+",text.lower()): vec[int(hashlib.sha256(token.encode()).hexdigest(),16)%dim]+=1
    norm=math.sqrt(sum(x*x for x in vec)) or 1
    return [x/norm for x in vec]
def embedding(text):
    if not(settings.embedding_base_url and settings.embedding_model): return local_embedding(text)
    url=settings.embedding_base_url.rstrip("/")+"/embeddings"; headers={"Authorization":f"Bearer {settings.embedding_api_key}"} if settings.embedding_api_key else {}
    response=httpx.post(url,headers=headers,json={"model":settings.embedding_model,"input":text},timeout=120); response.raise_for_status(); vector=response.json()["data"][0]["embedding"]
    if len(vector)!=settings.embedding_dimension: raise ValueError(f"Embedding dimension {len(vector)} does not match EMBEDDING_DIMENSION={settings.embedding_dimension}")
    return vector
def similarity(a,b): return sum(x*y for x,y in zip(a,b))
def classify(message,has_db,has_docs):
    m=message.lower(); doc=any(x in m for x in ["document","file","contract","pdf","uploaded","policy"]); db=any(x in m for x in ["total","average","count","database","sales","invoice","customer","orders"])
    if len(m.split())<6 and any(x in m for x in ["what about","and that","last year","those ones","it?"]): return "clarification"
    if (doc and db) or (has_db and has_docs and any(x in m for x in ["compare","combine","versus","with the"])): return "hybrid"
    if doc or (has_docs and not has_db): return "document"
    if db or has_db: return "database"
    return "general"
def llm(messages,temperature=0):
    if not(settings.llm_base_url and settings.llm_model): return None
    url=settings.llm_base_url.rstrip("/")+"/chat/completions"
    headers={"Authorization":f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    response=httpx.post(url,headers=headers,json={"model":settings.llm_model,"messages":messages,"temperature":temperature},timeout=120)
    response.raise_for_status(); return response.json()["choices"][0]["message"]["content"]
def llm_stream(messages,temperature=0):
    if not(settings.llm_base_url and settings.llm_model): return None
    url=settings.llm_base_url.rstrip("/")+"/chat/completions"; headers={"Authorization":f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    def generate():
        with httpx.stream("POST",url,headers=headers,json={"model":settings.llm_model,"messages":messages,"temperature":temperature,"stream":True},timeout=120) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data: "): continue
                payload=line[6:]
                if payload=="[DONE]": break
                try:
                    delta=json.loads(payload)["choices"][0]["delta"].get("content")
                    if delta: yield delta
                except (KeyError,IndexError,json.JSONDecodeError): continue
    return generate()
def json_object(value):
    cleaned=value.strip().removeprefix("```json").removesuffix("```").strip(); start=cleaned.find("{"); end=cleaned.rfind("}")
    if start<0 or end<start: raise ValueError("Model did not return a JSON object")
    return json.loads(cleaned[start:end+1])
def generate_sql(question,schema):
    prompt=f"Return one JSON object with keys sql, explanation, referenced_tables, referenced_columns. SQL must be one PostgreSQL SELECT. Allowed schema: {json.dumps(schema)}. Question: {question}"
    answer=llm([{"role":"system","content":"You generate safe read-only SQL as strict JSON only."},{"role":"user","content":prompt}])
    if answer:
        parsed=json_object(answer); sql=parsed.get("sql")
        if not isinstance(sql,str) or not sql.strip(): raise ValueError("Model JSON is missing sql")
        return sql.strip()
    words=set(re.findall(r"\w+",question.lower()))
    table=next((t for t in schema if t.lower() in words or t.lower().rstrip("s") in words),next(iter(schema),None))
    if not table: raise ValueError("No permitted tables")
    cols=schema[table]; numeric=next((c for c in cols if any(x in c.lower() for x in ["amount","total","value","price"])),None)
    if "count" in question.lower(): return f'SELECT COUNT(*) AS count FROM "{table}"'
    if numeric and any(x in question.lower() for x in ["total","sum"]): return f'SELECT SUM("{numeric}") AS total FROM "{table}"'
    return f'SELECT {", ".join(chr(34)+c+chr(34) for c in cols[:8])} FROM "{table}"'
