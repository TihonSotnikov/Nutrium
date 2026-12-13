import os
from uuid import uuid4

import pytest
from sqlalchemy.schema import CreateSchema, DropSchema

from nutrium.storage import Base, sessions


@pytest.fixture
def factory(tmp_path):
    url = os.getenv("NUTRIUM_TEST_POSTGRES")
    if not url:
        factory = sessions(f"sqlite:///{tmp_path / 'nutrium.sqlite'}")
        Base.metadata.create_all(factory.kw["bind"])
        yield factory
        return
    # A unique schema keeps each test isolated on the configured disposable database.
    schema = "test_" + uuid4().hex
    factory = sessions(url)
    engine = factory.kw["bind"]
    with engine.begin() as db:
        db.execute(CreateSchema(schema))
    scoped = engine.execution_options(schema_translate_map={None: schema})
    factory.configure(bind=scoped)
    try:
        Base.metadata.create_all(scoped)
        yield factory
    finally:
        with engine.begin() as db:
            db.execute(DropSchema(schema, cascade=True))
        engine.dispose()
