import pytest

from fastapi.testclient import TestClient

from app import create_app
from auth.dependencies import get_current_user_or_none


@pytest.mark.parametrize("path", ["/", "/index", "/index.html"])
def test_index_redirects_anonymous_user_to_login(path):
    response = TestClient(create_app(), follow_redirects=False).get(path)

    assert response.status_code == 302
    assert response.headers["location"] == "/login.html"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/", "/index", "/index.html"])
def test_index_redirects_authenticated_user_to_profile(path):
    app = create_app()
    app.dependency_overrides[get_current_user_or_none] = lambda: {"id": "user-id"}
    response = TestClient(app, follow_redirects=False).get(path)

    assert response.status_code == 302
    assert response.headers["location"] == "/profile.html"
    assert response.headers["cache-control"] == "no-store"
