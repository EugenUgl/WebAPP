import pytest
import requests
from unittest.mock import patch, Mock
from gateway.gateway import app

@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


@patch("gateway.gateway.requests.request")
def test_root_routes_to_frontend(mock_request, client):
    """Запрос на / должен уйти на frontend-service."""
    mock_request.return_value = Mock(
        content=b"frontend page",
        status_code=200,
        headers={}
    )
    client.get("/")
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://frontend-service:5000/"


@patch("gateway.gateway.requests.request")
def test_login_routes_to_auth(mock_request, client):
    """Запрос на /login должен уйти на auth-backend."""
    mock_request.return_value = Mock(
        content=b"login page",
        status_code=200,
        headers={}
    )
    client.post("/login", data={"username": "test"})
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://auth-backend:5000/login"


@patch("gateway.gateway.requests.request")
def test_headers_are_forwarded_except_host(mock_request, client):
    """Заголовок Host не должен уходить на бэкенд, остальные — должны."""
    mock_request.return_value = Mock(content=b"ok", status_code=200, headers={})
    client.get("/dashboard", headers={"X-Custom": "value", "Host": "localhost:8080"})
    _, kwargs = mock_request.call_args
    forwarded_headers = kwargs["headers"]
    assert "Host" not in forwarded_headers
    assert forwarded_headers["X-Custom"] == "value"


@patch("gateway.gateway.requests.request")
def test_location_header_rewritten(mock_request, client):
    """Заголовок Location должен быть переписан с внутреннего адреса на адрес шлюза."""
    mock_request.return_value = Mock(
        content=b"redirect",
        status_code=302,
        headers={"Location": "http://auth-backend:5000/dashboard"}
    )
    response = client.post("/login", base_url="http://localhost:8080")
    assert response.status_code == 302
    assert response.headers["Location"] == "http://localhost:8080/dashboard"


@patch("gateway.gateway.requests.request")
def test_connection_error_returns_502(mock_request, client):
    """При ConnectionError шлюз должен вернуть 502."""
    mock_request.side_effect = requests.exceptions.ConnectionError
    response = client.get("/")
    assert response.status_code == 502
    assert b"Error 502: Bad Gateway" in response.data


@patch("gateway.gateway.requests.request")
def test_dashboard_routes_to_profile(mock_request, client):
    """Кабинет обслуживает отдельный сервис, не авторизация."""
    mock_request.return_value = Mock(content=b"cabinet", status_code=200, headers={})
    client.get("/dashboard")
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://user-profile-service:5000/dashboard"


@patch("gateway.gateway.requests.request")
def test_users_routes_to_profile(mock_request, client):
    """Список пользователей и смена прав идут в сервис кабинета."""
    mock_request.return_value = Mock(content=b"users", status_code=200, headers={})
    client.post("/users/2/admin", data={"is_admin": "1"})
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://user-profile-service:5000/users/2/admin"


@patch("gateway.gateway.requests.request")
def test_profile_location_header_rewritten(mock_request, client):
    """Location кабинета переписывается на адрес шлюза."""
    mock_request.return_value = Mock(
        content=b"redirect",
        status_code=302,
        headers={"Location": "http://user-profile-service:5000/users"},
    )
    response = client.get("/logout", base_url="http://localhost:8080")
    assert response.status_code == 302
    assert response.headers["Location"] == "http://localhost:8080/users"


@patch("gateway.gateway.requests.request")
def test_feed_routes_to_feed_service(mock_request, client):
    """Запрос на /feed/home должен уйти в сервис ленты."""
    mock_request.return_value = Mock(content=b"feed", status_code=200, headers={})
    client.get("/feed/home")
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://feed-service:5000/feed/home"


@patch("gateway.gateway.requests.request")
def test_feed_user_routes_to_feed_service(mock_request, client):
    """Запрос на /feed/users/<username> должен уйти в сервис ленты."""
    mock_request.return_value = Mock(content=b"feed", status_code=200, headers={})
    client.get("/feed/users/someone")
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://feed-service:5000/feed/users/someone"


@patch("gateway.gateway.requests.request")
def test_books_routes_to_books_service(mock_request, client):
    """Запрос на /books должен уйти в сервис книг."""
    mock_request.return_value = Mock(content=b"books", status_code=200, headers={})
    client.get("/books")
    mock_request.assert_called_once()
    _, kwargs = mock_request.call_args
    assert kwargs["url"] == "http://books-service:5000/books"


def test_internal_route_is_hidden(client):
    """Внутренний маршрут авторизации снаружи не проксируется."""
    response = client.get("/internal/me")
    assert response.status_code == 404
    assert b"404 Not Found" in response.data


def test_internal_posts_route_is_hidden(client):
    """Внутренний маршрут поста книги снаружи не проксируется."""
    response = client.get("/internal/posts")
    assert response.status_code == 404
    assert b"404 Not Found" in response.data


def test_internal_books_route_is_hidden(client):
    """Внутренний список книг снаружи не проксируется."""
    response = client.get("/internal/books")
    assert response.status_code == 404
    assert b"404 Not Found" in response.data


@patch("gateway.gateway.requests.request")
def test_body_is_forwarded(mock_request, client):
    """Тело запроса должно передаваться бэкенду без изменений."""
    mock_request.return_value = Mock(content=b"ok", status_code=200, headers={})
    payload = b'{"key": "value"}'
    client.post("/login", data=payload)
    _, kwargs = mock_request.call_args
    assert kwargs["data"] == payload