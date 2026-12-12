from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai_agents.router import sesiones
from app.db import engine, get_db
from app.main import app


@pytest.fixture
def db_session() -> Iterator[Session]:
    """Sesión dentro de una transacción que se revierte al final: las pruebas no ensucian la BD."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    # INT-002: el análisis de P1 abre sesiones propias (y confirma); en las pruebas viven DENTRO de la transacción que se revierte al final.
    enlace = db_session.get_bind()
    app.dependency_overrides[sesiones] = lambda: (lambda: Session(bind=enlace, join_transaction_mode="create_savepoint", expire_on_commit=False))
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
