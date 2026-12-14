"""The worker: prepares uploaded files for search, one at a time.

    python -m app.worker

A job is a document version with the status `indexing`, so the jobs are rows in MySQL and
nothing is lost when a process stops: a file that was being prepared is prepared again when
the worker starts. The backend makes a job by storing an upload, and the frontend asks for the
project until the status changes.

Run one worker. It takes the oldest job first, which is what keeps two versions of one document
in order. This is a fixed loop, not an agent: every job is the same three steps, on at most
200 passages.
"""

from __future__ import annotations

import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .db import make_engine
from .index import ChromaIndex, collection_name
from .indexing import Indexer
from .models import DocumentVersion
from .settings import load_settings

logger = logging.getLogger(__name__)

POLL_SECONDS = 1.0


def run_pending(sessions: sessionmaker[Session], indexer: Indexer) -> int:
    """Prepare every file that is waiting, oldest first. Returns how many there were."""
    done = 0
    while True:
        with sessions() as db:
            row_id = db.scalar(
                select(DocumentVersion.id)
                .where(DocumentVersion.status == "indexing")
                .order_by(DocumentVersion.id)
                .limit(1)
            )
        if row_id is None:
            return done
        indexer.run(row_id)  # leaves the row `used` or `failed`, so it is not found again
        done += 1


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
    settings = load_settings()
    sessions = sessionmaker(make_engine(settings.database_url))
    index = ChromaIndex(settings.chroma_host, settings.chroma_port, collection_name(settings.ai))
    indexer = Indexer(sessions, index, settings.ai)
    logger.info("Waiting for uploads to index")
    while True:
        try:
            done = run_pending(sessions, indexer)
            if done:
                logger.info("Indexed %s file(s)", done)
        except Exception:  # MySQL is not there yet, or not any more: try again
            logger.exception("The worker could not read its jobs")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
