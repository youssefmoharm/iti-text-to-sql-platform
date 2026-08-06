import argparse
from sqlalchemy import select
from app.database import Base,SessionLocal,engine
from app.models import Tenant,User
from app.security import hash_password

parser=argparse.ArgumentParser(); parser.add_argument("--tenant",default="demo"); parser.add_argument("--name",default="Demo Tenant"); parser.add_argument("--email",default="admin@example.com"); parser.add_argument("--password",default="ChangeMe123!"); args=parser.parse_args()
Base.metadata.create_all(engine)
with SessionLocal() as db:
    tenant=db.scalar(select(Tenant).where(Tenant.code==args.tenant))
    if not tenant: tenant=Tenant(name=args.name,code=args.tenant); db.add(tenant); db.flush()
    user=db.scalar(select(User).where(User.tenant_id==tenant.id,User.email==args.email))
    if not user: db.add(User(tenant_id=tenant.id,email=args.email,full_name="Tenant Admin",password_hash=hash_password(args.password),is_tenant_admin=True))
    db.commit(); print(f"Seeded tenant={args.tenant} admin={args.email}")

