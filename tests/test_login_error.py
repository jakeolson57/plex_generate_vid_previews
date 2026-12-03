"""The login page tells the user when their credentials were wrong."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plex_generate_previews.web import main

ERROR_TEXT = "Incorrect username or password."


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        main.app.dependency_overrides[main.get_session] = lambda: session
        yield TestClient(main.app)
    main.app.dependency_overrides.clear()
    engine.dispose()


def test_login_page_has_no_error_by_default(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert ERROR_TEXT not in response.text


def test_wrong_password_shows_error(client, monkeypatch):
    monkeypatch.setattr(main, "ADMIN_PASSWORD", "correct-horse")
    response = client.post(
        "/login", data={"username": "admin", "password": "wrong"}
    )
    assert response.url.path == "/login"
    assert ERROR_TEXT in response.text
    assert "token" not in client.cookies


def test_error_query_value_is_not_echoed(client):
    response = client.get("/login", params={"error": "Call 555-0100 for support"})
    assert ERROR_TEXT in response.text
    assert "555-0100" not in response.text
