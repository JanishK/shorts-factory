import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:5432/shorts_test")
# Tests must not depend on credentials present on the host.
for var in ("ANTHROPIC_API_KEY", "YOUTUBE_API_KEY", "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET",
            "LLM_PROVIDER", "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "NEWSAPI_KEY"):
    os.environ[var] = ""
os.environ["LLM_PROVIDER"] = "ollama"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"  # nothing listens here: fast "unreachable"

# Safety: the suite drops and truncates every table. Never let it touch a real database.
_dbname = os.environ["DATABASE_URL"].rsplit("/", 1)[-1].split("?")[0]
if "test" not in _dbname:
    raise RuntimeError(f"Refusing to run tests against database '{_dbname}': its name must contain 'test'.")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import settings_service  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _clean():
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        seed(db)
        # Most tests exercise the human approval gate; the automatic QC-score
        # review (on by default) has its own tests in test_auto_review.py.
        settings_service.update(db, {"auto_review": False}, "test")
        db.commit()
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    return TestClient(app)
