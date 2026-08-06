from celery import Celery
from app.config import get_settings
from app.database import SessionLocal
from app.models import File

settings=get_settings(); celery=Celery("document-worker",broker=settings.celery_broker_url,backend=settings.celery_broker_url)
celery.conf.update(task_acks_late=True,task_reject_on_worker_lost=True,broker_connection_retry_on_startup=True)
@celery.task(bind=True,autoretry_for=(Exception,),retry_backoff=True,max_retries=3)
def process_document(self,file_id:str):
    from app.api.routes import process_file
    with SessionLocal() as db:
        file=db.get(File,file_id)
        if not file: return {"status":"missing"}
        process_file(db,file); return {"status":file.processing_status,"file_id":file.id}

