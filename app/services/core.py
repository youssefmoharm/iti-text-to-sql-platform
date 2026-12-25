import csv, hashlib, io, json, logging, math, re, time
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
    return {"host":c.host,"port":c.port,"dbname":c.database_name,"user":c.username,"password":decrypt(c.encrypted_password),"sslmode":"require" if c.ssl_enabled else "prefer","connect_timeout":5,"prepare_threshold":None}
def test_connection(c):
    with psycopg.connect(**pg_kwargs(c)) as conn:
        with conn.cursor() as cur: cur.execute("SELECT current_database(), current_user"); return cur.fetchone()
def discover(c):
    q="""SELECT c.table_schema,c.table_name,t.table_type,c.column_name,c.data_type,c.ordinal_position,c.is_nullable
    FROM information_schema.columns c JOIN information_schema.tables t USING(table_schema,table_name)
    WHERE c.table_schema NOT IN ('pg_catalog','information_schema') AND (%(schemas)s::text[] IS NULL OR c.table_schema = ANY(%(schemas)s::text[])) ORDER BY 1,2,6"""
    key_q="""SELECT tc.table_schema,tc.table_name,kcu.column_name,tc.constraint_type,
    ccu.table_schema,ccu.table_name,ccu.column_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu ON tc.constraint_name=kcu.constraint_name AND tc.table_schema=kcu.table_schema
    LEFT JOIN information_schema.constraint_column_usage ccu ON tc.constraint_name=ccu.constraint_name AND tc.table_schema=ccu.table_schema
    WHERE tc.constraint_type IN ('PRIMARY KEY','FOREIGN KEY') AND tc.table_schema NOT IN ('pg_catalog','information_schema') AND (%(schemas)s::text[] IS NULL OR tc.table_schema = ANY(%(schemas)s::text[]))"""
    with psycopg.connect(**pg_kwargs(c)) as conn:
        with conn.cursor() as cur:
            params={"schemas":list((c.connection_options or {}).get("schemas") or []) or None}
            cur.execute(q,params); columns=cur.fetchall(); cur.execute(key_q,params); keys=cur.fetchall(); return {"columns":columns,"keys":keys}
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
def validate_sql(sql:str, allowed:dict, row_filters:dict|None=None, max_rows:int|None=None, column_rules:dict|None=None, masked:dict|None=None):
    """Validate and rewrite one SELECT. When masked ({table: {column: kind}}) is given, also return
    {output column name: kind}: a masked column may only be selected directly in the outermost
    SELECT, so the mask can follow it through an alias; any other use of it is rejected."""
    if "--" in sql or "/*" in sql or "*/" in sql: raise UnsafeSQL("SQL comments are forbidden")
    try: statements=sqlglot.parse(sql,read="postgres")
    except Exception as e: raise UnsafeSQL(f"Invalid SQL: {e}")
    if len(statements)!=1: raise UnsafeSQL("Exactly one SQL statement is required")
    tree=statements[0]
    if not isinstance(tree,(exp.Select,exp.Union,exp.Subquery)) and not tree.find(exp.Select): raise UnsafeSQL("Only read-only SELECT/WITH queries are allowed")
    forbidden=(exp.Insert,exp.Update,exp.Delete,exp.Create,exp.Drop,exp.Alter,exp.Command,exp.Merge)
    if any(tree.find(x) for x in forbidden): raise UnsafeSQL("Destructive or administrative SQL is forbidden")
    ctes={c.alias_or_name for c in tree.find_all(exp.CTE)}
    if ctes & set(allowed): raise UnsafeSQL("CTE names may not shadow permitted tables")
    tables={t.name for t in tree.find_all(exp.Table) if t.name not in ctes}
    if any((t.db or "").lower() in {"pg_catalog","information_schema"} for t in tree.find_all(exp.Table)): raise UnsafeSQL("System schemas are forbidden")
    missing=tables-set(allowed)
    if missing: raise UnsafeSQL(f"Unauthorized tables: {sorted(missing)}")
    stars=list(tree.find_all(exp.Star))
    if any(not isinstance(star.parent,exp.Count) for star in stars): raise UnsafeSQL("Wildcard columns are forbidden; select permitted columns explicitly")
    table_nodes=list(tree.find_all(exp.Table)); aliases={t.alias_or_name:t.name for t in table_nodes}
    rules=column_rules or {}; output_masks={}
    output_aliases={a.alias for a in tree.find_all(exp.Alias) if a.alias}
    for col in tree.find_all(exp.Column):
        scope=col.find_ancestor(exp.Select)
        scope_tables={t.name for t in table_nodes if t.name in tables and t.find_ancestor(exp.Select) is scope}
        sources=_column_sources(col,aliases,{t:allowed[t] for t in scope_tables}) if not col.table else []
        if not sources: sources=_column_sources(col,aliases,{t:allowed[t] for t in tables})
        if not sources and not col.table and col.name in output_aliases and col.find_ancestor(exp.Order,exp.Group,exp.Having): continue
        if not sources: raise UnsafeSQL(f"Unauthorized column: {col.sql()}")
        if len(sources)>1 and not col.table: raise UnsafeSQL(f"Ambiguous unqualified column: {col.name}")
        for source in sources:
            kind=(masked or {}).get(source,{}).get(col.name)
            if kind:
                holder=col.parent if isinstance(col.parent,exp.Alias) else col
                if not (isinstance(tree,exp.Select) and holder.parent is tree and holder in tree.expressions):
                    raise UnsafeSQL(f"Masked column can only be selected directly: {source}.{col.name}")
                output_masks[holder.alias_or_name]=kind
            policy=rules.get(source,{}).get(col.name,{"can_filter":True,"can_aggregate":True})
            if col.find_ancestor(exp.Where,exp.Having,exp.Join) and not policy.get("can_filter",True): raise UnsafeSQL(f"Column cannot be used for filtering: {source}.{col.name}")
            if col.find_ancestor(exp.AggFunc) and not policy.get("can_aggregate",True): raise UnsafeSQL(f"Column cannot be aggregated: {source}.{col.name}")
    masked_names={name.lower() for name in output_masks}
    for col in tree.find_all(exp.Column):
        if not col.table and col.name.lower() in masked_names and col.find_ancestor(exp.Order,exp.Group,exp.Having,exp.Where):
            raise UnsafeSQL(f"Masked column can only be selected directly: {col.name}")
    dangerous={"pg_read_file","pg_read_binary_file","pg_ls_dir","pg_stat_file","lo_import","lo_export","lo_get","dblink","pg_sleep","current_setting","set_config",
               "query_to_xml","query_to_xml_and_xmlschema","cursor_to_xml","table_to_xml","database_to_xml","schema_to_xml","pg_terminate_backend","pg_cancel_backend"}
    used={f.name.lower() for f in tree.find_all(exp.Func) if getattr(f,"name",None)}
    if used & dangerous: raise UnsafeSQL(f"Administrative functions are forbidden: {sorted(used & dangerous)}")
    # Functions sqlglot does not recognise (exp.Anonymous) are rejected unless listed here:
    # several Postgres functions (query_to_xml, for one) run a SQL *string*, which would
    # bypass every table, column and row-filter check in this validator.
    safe_anonymous={"date_part","to_char","initcap","split_part","age"}
    unknown={f.name.lower() for f in tree.find_all(exp.Anonymous)}-safe_anonymous
    if unknown: raise UnsafeSQL(f"Functions not on the allowlist: {sorted(unknown)}")
    filters=row_filters or {}
    # Inject mandatory row filters into every SELECT scope that reads a filtered table.
    # The table's alias is used as qualifier so aliased tables, joins, subqueries and
    # UNION branches are all constrained, not only the outermost query.
    for table_node in list(tree.find_all(exp.Table)):
        values=filters.get(table_node.name)
        if not values or table_node.name in ctes: continue
        scope=table_node.find_ancestor(exp.Select)
        if scope is None: raise UnsafeSQL("Could not determine where to apply row filters")
        for column,value in values.items():
            if column not in allowed.get(table_node.name,[]): raise UnsafeSQL(f"Invalid row-filter column: {table_node.name}.{column}")
            scope.where(exp.EQ(this=exp.column(column,table=table_node.alias_or_name),expression=exp.convert(value)),copy=False)
    limit=max_rows or settings.sql_max_rows
    if not tree.args.get("limit"): tree=tree.limit(limit)
    else:
        try:
            if int(tree.args["limit"].expression.name)>limit: tree.set("limit",exp.Limit(expression=exp.Literal.number(limit)))
        except Exception: tree.set("limit",exp.Limit(expression=exp.Literal.number(limit)))
    if masked is not None: return tree.sql(dialect="postgres"),sorted(tables),output_masks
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
    m=message.lower(); doc=any(x in m for x in ["document","file","contract","pdf","uploaded","policy","forecast","terms","clause","notice","penalty","agreement","according to"]); db=any(x in m for x in ["total","average","count","database","sales","invoice","customer","orders"])
    if len(m.split())<6 and any(x in m for x in ["what about","and that","last year","those ones","it?"]): return "clarification"
    if (doc and db) or (has_db and has_docs and any(x in m for x in ["compare","combine","versus","with the"])): return "hybrid"
    if doc or (has_docs and not has_db): return "document"
    if db or has_db: return "database"
    return "general"
def llm(messages,temperature=0):
    if not(settings.llm_base_url and settings.llm_model): return None
    url=settings.llm_base_url.rstrip("/")+"/chat/completions"
    headers={"Authorization":f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    response=httpx.post(url,headers=headers,json={"model":settings.llm_model,"messages":messages,"temperature":temperature},timeout=settings.llm_timeout)
    response.raise_for_status(); return response.json()["choices"][0]["message"]["content"]
log=logging.getLogger(__name__)
def safe_llm(messages,temperature=0):
    """Call the model, but treat any provider failure (timeout, 4xx/5xx, rate limit, no credit) as "no model"."""
    try: return llm(messages,temperature)
    except Exception as e: log.warning("LLM call failed, using rule-based path: %s",e.__class__.__name__); return None
def llm_stream(messages,temperature=0):
    if not(settings.llm_base_url and settings.llm_model): return None
    url=settings.llm_base_url.rstrip("/")+"/chat/completions"; headers={"Authorization":f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    def generate():
        with httpx.stream("POST",url,headers=headers,json={"model":settings.llm_model,"messages":messages,"temperature":temperature,"stream":True},timeout=settings.llm_timeout) as response:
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
    """Return (sql, engine). engine is "model" or "rules"; the rules are used when no model is set up or the call fails."""
    prompt=(f"Return one JSON object with keys sql, explanation, referenced_tables, referenced_columns. SQL must be one PostgreSQL SELECT that uses only the tables and columns below. "
            "Include every value you rank, filter or aggregate by as an output column with a clear alias (for example the count next to the country). "
            "Do not invent literal values you cannot see in the schema: for a negation such as 'unpaid', prefer status <> 'paid' over guessing a status name. "
            f"Allowed schema: {json.dumps(schema)}. Question: {question}")
    answer=safe_llm([{"role":"system","content":"You generate safe read-only SQL as strict JSON only."},{"role":"user","content":prompt}])
    if answer:
        try:
            sql=json_object(answer).get("sql")
            if isinstance(sql,str) and sql.strip(): return sql.strip(),"model"
        except (ValueError,AttributeError): pass
        log.warning("LLM returned no usable SQL, using rule-based path")
    return fallback_sql(question,schema),"rules"

NUMERIC_HINTS=("amount","total","value","price","revenue","quantity","cost","balance","score")
STATUS_WORDS={"paid","pending","approved","completed","cancelled","canceled","shipped","overdue","open","closed","active","draft"}
def _singular(word:str)->str:
    return word[:-3]+"y" if word.endswith("ies") else word[:-1] if word.endswith("s") and not word.endswith("ss") else word
def _q(table:str,column:str)->str: return f'"{table}"."{column}"'
def fallback_sql(question:str,schema:dict)->str:
    """Deterministic, offline NL-to-SQL used when no LLM is configured.

    It understands counts, totals, averages, minimum/maximum, "by <column>" grouping
    (following a foreign key such as customer_id when needed), "top N" ranking and
    common status words. Everything it produces still goes through validate_sql."""
    if not schema: raise ValueError("No permitted tables")
    text=question.lower(); words=re.findall(r"[a-z_]+|\d+",text); singular={_singular(w) for w in words}|set(words)
    def mentions(name:str)->bool:
        name=name.lower(); return name in singular or _singular(name) in singular or name.replace("_"," ") in text
    measure_words=set(NUMERIC_HINTS)
    table=next((t for t in schema if mentions(t) and any(mentions(c) or c.split("_")[-1] in singular for c in schema[t] if any(h in c for h in NUMERIC_HINTS))),None)
    table=table or next((t for t in schema if mentions(t)),None)
    table=table or next((t for t in schema if any(mentions(c) for c in schema[t] if c not in {"id","tenant_code"})),None) or next(iter(schema))
    cols=schema[table]
    numeric=[c for c in cols if any(h in c.lower() for h in NUMERIC_HINTS)]
    measure=next((c for c in numeric if mentions(c) or any(part in singular for part in c.lower().split("_") if part in measure_words)),numeric[0] if numeric else None)
    agg=None
    if re.search(r"\b(how many|count|number of)\b",text): agg="COUNT"
    elif re.search(r"\b(average|avg|mean)\b",text): agg="AVG"
    elif re.search(r"\b(total|sum|revenue|overall)\b",text): agg="SUM"
    elif re.search(r"\b(max|maximum|highest|largest|biggest)\b",text): agg="MAX"
    elif re.search(r"\b(min|minimum|lowest|smallest)\b",text): agg="MIN"
    top=re.search(r"\btop\s+(\d+)",text); top_n=int(top.group(1)) if top else None
    if top_n and not agg: agg="SUM" if measure else "COUNT"
    group_col=None; join=None
    group_match=re.search(r"\b(?:by|per|for each|each|grouped by)\s+([a-z_]+)",text)
    candidates=[group_match.group(1)] if group_match else []
    if top_n: candidates+= [w for w in words if w not in {"top"}]
    for word in candidates:
        w=_singular(word)
        own=next((c for c in cols if c.lower() in {word,w} and c!=measure),None)
        if own: group_col=_q(table,own); break
        for other,other_cols in schema.items():
            if other==table: continue
            fk=f"{_singular(other)}_id"
            if fk not in cols or "id" not in other_cols: continue
            label=next((c for c in other_cols if c.lower() in {word,w}),None)
            if not label and w in {other.lower(),_singular(other.lower())}: label=next((c for c in other_cols if c in {"name","title","label"}),None)
            if label:
                join=f' JOIN "{other}" ON {_q(other,"id")} = {_q(table,fk)}'; group_col=_q(other,label); break
        if group_col: break
    where=""
    nouns={table.lower(),_singular(table.lower())}
    status=next((w for i,w in enumerate(words) if w in STATUS_WORDS and ((i+1<len(words) and words[i+1] in nouns) or (i>0 and words[i-1] in {"status","are","is","were"}))),None)
    if status and "status" in cols: where=f" WHERE {_q(table,'status')} = '{status}'"
    if agg=="COUNT": metric="COUNT(*)"; alias="count"
    elif agg and measure: metric=f"{agg}({_q(table,measure)})"; alias=f"{ {'SUM':'total','AVG':'average','MAX':'max','MIN':'min'}[agg]}_{measure}"
    else: metric=None; alias=None
    if metric and group_col:
        order=f" ORDER BY {alias} DESC"+(f" LIMIT {top_n}" if top_n else "")
        return f"SELECT {group_col}, {metric} AS {alias} FROM \"{table}\"{join or ''}{where} GROUP BY {group_col}{order}"
    if metric: return f"SELECT {metric} AS {alias} FROM \"{table}\"{where}"
    visible=[c for c in cols if c!="tenant_code"][:8] or cols[:8]
    order=f" ORDER BY {_q(table,measure)} DESC" if measure and re.search(r"\b(largest|biggest|highest|top)\b",text) else ""
    return f"SELECT {', '.join(_q(table,c) for c in visible)} FROM \"{table}\"{where}{order}"

def _fmt(value):
    if isinstance(value,float) and value.is_integer(): value=int(value)
    if isinstance(value,int) and not isinstance(value,bool): return f"{value:,}"
    if isinstance(value,float): return f"{value:,.2f}"
    return str(value)
def _label(column:str)->str: return column.replace("_"," ").strip().capitalize()
def summarize_rows(rows:list[dict])->str:
    if not rows: return "The query ran successfully but returned no matching rows."
    if len(rows)==1 and len(rows[0])==1:
        (column,value),=rows[0].items(); return f"{_label(column)}: {_fmt(value)}."
    if len(rows[0])==2:
        lines=[f"- {_fmt(a)}: {_fmt(b)}" for a,b in (tuple(r.values()) for r in rows[:10])]
        return f"Found {len(rows)} result{'s' if len(rows)!=1 else ''}:\n"+"\n".join(lines)
    return f"Found {len(rows)} row{'s' if len(rows)!=1 else ''}. The full result is shown in the table below."
def best_passage(question:str,content:str,limit:int=2)->str:
    sentences=[re.sub(r"^(?:[A-Z]{2,}\s+)+(?=[A-Z][a-z])","",x.strip()) for x in re.split(r"(?<=[.!?])\s+|\n+",content) if x.strip()]
    if not sentences: return content[:400]
    q={_singular(w) for w in re.findall(r"\w+",question.lower()) if len(w)>2}
    scored=sorted(range(len(sentences)),key=lambda i:-len(q & {_singular(w) for w in re.findall(r"\w+",sentences[i].lower())}))
    keep=sorted(scored[:limit]); return " ".join(sentences[i] for i in keep)
