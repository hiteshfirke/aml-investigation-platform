import os

import pytest
from sqlalchemy import create_engine, text

URI = os.getenv("AML_TEST_POSTGRES_URI")


def _reset(engine):
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS live CASCADE"))
        c.execute(text("DROP SCHEMA IF EXISTS labels CASCADE"))


@pytest.fixture
def engine():
    eng = create_engine(URI)
    _reset(eng)
    yield eng
    _reset(eng)
    eng.dispose()
