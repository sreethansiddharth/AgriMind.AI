"""Background job runner.

A thread pool is used for the single-node pilot. Jobs receive their own DB session and
must be idempotent so they can be retried. Replace with Celery/RQ workers when scaling.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.core.database import SessionLocal

log = logging.getLogger("agrimind.jobs")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agrimind-job")


def _run(fn, args, kwargs):
    db = SessionLocal()
    try:
        fn(db, *args, **kwargs)
        db.commit()
    except Exception:
        db.rollback()
        log.exception("Background job %s failed", getattr(fn, "__name__", fn))
    finally:
        db.close()


def enqueue(fn, *args, **kwargs) -> None:
    if get_settings().jobs_eager:
        _run(fn, args, kwargs)
    else:
        _pool.submit(_run, fn, args, kwargs)
