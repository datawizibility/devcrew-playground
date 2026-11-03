import os
import subprocess
import sys

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

import app.db
from app.config import settings
from app.db import create_test_database, drop_test_database


@pytest.fixture(scope="session", autouse=True)
async def test_database():
    await drop_test_database()
    await create_test_database()
    engine = create_async_engine(settings.database_url_test, poolclass=NullPool)
    app.db.engine = engine
    app.db.SessionLocal.configure(bind=engine)
    yield engine
    await engine.dispose()
    await drop_test_database()


@pytest.fixture(scope="session", autouse=True)
async def applied_migrations(test_database):
    env = {**os.environ, "DATABASE_URL": settings.database_url_test}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        env=env,
    )
