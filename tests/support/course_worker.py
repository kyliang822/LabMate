"""Test-only consumer: real Celery/Redis/PostgreSQL, deterministic embedding delay."""
import time
from worker import tasks


def fixture_embedding(chunks):
    time.sleep(.3)
    return 'course-fixture',2,[[1.,0.] for _ in chunks]


if __name__=='__main__':
    tasks.embed_chunks=fixture_embedding
    tasks.app.worker_main(['worker','--pool=solo','--concurrency=1','--loglevel=WARNING','-Q','materials'])
