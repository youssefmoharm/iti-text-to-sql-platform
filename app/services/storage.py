from pathlib import Path
from app.config import get_settings

settings=get_settings()
def _s3():
    import boto3  # imported lazily: only needed when STORAGE_BACKEND=s3
    return boto3.client("s3",endpoint_url=settings.s3_endpoint_url,aws_access_key_id=settings.s3_access_key,aws_secret_access_key=settings.s3_secret_key,region_name=settings.s3_region)
def ensure_bucket():
    if settings.storage_backend!="s3": return
    client=_s3()
    try: client.head_bucket(Bucket=settings.s3_bucket)
    except Exception: client.create_bucket(Bucket=settings.s3_bucket)
def save_bytes(tenant_id:str,name:str,data:bytes)->str:
    if settings.storage_backend=="s3":
        ensure_bucket(); key=f"{tenant_id}/{name}"; _s3().put_object(Bucket=settings.s3_bucket,Key=key,Body=data); return f"s3://{settings.s3_bucket}/{key}"
    directory=settings.upload_directory/tenant_id; directory.mkdir(parents=True,exist_ok=True); path=directory/name; path.write_bytes(data); return str(path)
def local_path(uri:str)->Path:
    if not uri.startswith("s3://"): return Path(uri)
    _,_,rest=uri.partition("s3://"); bucket,_,key=rest.partition("/"); target=settings.upload_directory/".cache"/key; target.parent.mkdir(parents=True,exist_ok=True); _s3().download_file(bucket,key,str(target)); return target
def remove(uri:str):
    if uri.startswith("s3://"):
        _,_,rest=uri.partition("s3://"); bucket,_,key=rest.partition("/"); _s3().delete_object(Bucket=bucket,Key=key)
    else: Path(uri).unlink(missing_ok=True)

