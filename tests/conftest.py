import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="docflow-test-")
os.environ.update(
    DOCFLOW_DATA_DIR=_tmp,
    DOCFLOW_DATABASE_URL=f"sqlite:///{_tmp}/test.db",
    DOCFLOW_PROVIDER="mock",
    DOCFLOW_REDIS_URL="",
    DOCFLOW_AUDIT_RATE="0",
    DOCFLOW_WEBHOOK_URL="",
)


@pytest.fixture(autouse=True, scope="session")
def _db():
    from docflow import db

    db.init_db()
    yield
