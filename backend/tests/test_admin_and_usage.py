import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.bootstrap import ensure_admin_user
from app.core.config import get_settings
from app.main import app


@pytest.fixture
async def client() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _sign_up(client: AsyncClient) -> tuple[str, str]:
    email = f"user_{uuid.uuid4().hex}@example.com"
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert response.status_code == 201, response.text
    return email, response.json()["access_token"]


@pytest.mark.asyncio
async def test_default_admin_can_log_in(client: AsyncClient) -> None:
    settings = get_settings()
    await ensure_admin_user(settings.admin_email, settings.admin_password)

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["is_admin"] is True


@pytest.mark.asyncio
async def test_projects_survive_relogin(client: AsyncClient) -> None:
    email, token = await _sign_up(client)
    created = await client.post(
        "/api/v1/projects",
        json={"title": "重新登录后仍可见", "page_count": 6},
        headers=_auth(token),
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    again = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    assert again.status_code == 200
    listed = await client.get("/api/v1/projects", headers=_auth(again.json()["access_token"]))
    assert listed.status_code == 200
    assert project_id in [project["id"] for project in listed.json()]


@pytest.mark.asyncio
async def test_stats_summary_requires_admin(client: AsyncClient) -> None:
    anonymous = await client.get("/api/v1/stats/summary")
    assert anonymous.status_code == 401

    _, token = await _sign_up(client)
    normal = await client.get("/api/v1/stats/summary", headers=_auth(token))
    assert normal.status_code == 403

    settings = get_settings()
    await ensure_admin_user(settings.admin_email, settings.admin_password)
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    admin = await client.get(
        "/api/v1/stats/summary", headers=_auth(admin_login.json()["access_token"])
    )
    assert admin.status_code == 200, admin.text
    body = admin.json()
    assert body["days"] == 30
    assert len(body["daily"]) >= 1
    assert isinstance(body["recent"], list)


@pytest.mark.asyncio
async def test_visit_event_is_counted(client: AsyncClient) -> None:
    visitor_id = uuid.uuid4().hex
    visit = await client.post("/api/v1/stats/visit", json={"visitor_id": visitor_id})
    assert visit.status_code == 200, visit.text
    assert visit.json()["ok"] is True

    settings = get_settings()
    await ensure_admin_user(settings.admin_email, settings.admin_password)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    summary = await client.get(
        "/api/v1/stats/summary", headers=_auth(login.json()["access_token"])
    )
    assert summary.status_code == 200
    assert summary.json()["total_visits"] >= 1


@pytest.mark.asyncio
async def test_visit_rejects_malformed_visitor_id(client: AsyncClient) -> None:
    response = await client.post("/api/v1/stats/visit", json={"visitor_id": "bad id!"})
    assert response.status_code == 422
