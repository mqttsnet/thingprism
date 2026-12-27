import uuid

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from thingprism.core.errors import Forbidden, NotFound
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import NewUser, UserOut
from thingprism.modules.workspace import service
from thingprism.modules.workspace.models import Membership
from thingprism.modules.workspace.schemas import Role


def test_owner_sees_default_workspace(client: TestClient, owner: dict[str, str]) -> None:
    workspaces = client.get("/api/workspaces").json()

    assert [(w["name"], w["role"]) for w in workspaces] == [("我的工作区", "owner")]
    detail = client.get(f"/api/workspaces/{workspaces[0]['id']}")
    assert detail.status_code == 200
    assert detail.json()["role"] == "owner"


def test_non_member_gets_not_found(app: FastAPI, client: TestClient, owner: dict[str, str]) -> None:
    workspace_id = client.get("/api/workspaces").json()[0]["id"]
    with app.state.session_factory.begin() as session:
        identity.create_user(
            session,
            NewUser(email="other@example.com", display_name="Other", password="another long password"),
        )
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "other@example.com", "password": "another long password"})

    assert client.get("/api/workspaces").json() == []
    response = client.get(f"/api/workspaces/{workspace_id}")
    assert response.status_code == 404


def _request() -> Request:
    return Request({"type": "http", "headers": []})


@pytest.mark.parametrize(
    ("role", "minimum", "allowed"),
    [
        (Role.VIEWER, Role.VIEWER, True),
        (Role.VIEWER, Role.MEMBER, False),
        (Role.MEMBER, Role.MEMBER, True),
        (Role.ADMIN, Role.MEMBER, True),
        (Role.ADMIN, Role.OWNER, False),
    ],
)
def test_role_ranking(
    app: FastAPI, client: TestClient, owner: dict[str, str], role: Role, minimum: Role, allowed: bool
) -> None:
    workspace_id = uuid.UUID(client.get("/api/workspaces").json()[0]["id"])
    with app.state.session_factory.begin() as session:
        member = identity.create_user(
            session, NewUser(email=f"{role}@example.com", display_name=role, password="member long password")
        )
        session.add(Membership(workspace_id=workspace_id, user_id=member.id, role=role))
    check = service.require_role(minimum)

    with app.state.session_factory() as session:
        if allowed:
            assert (
                check(workspace_id=workspace_id, user=member, session=session, request=_request()).role
                == role
            )
        else:
            with pytest.raises(Forbidden):
                check(workspace_id=workspace_id, user=member, session=session, request=_request())


def test_unknown_workspace_is_not_found(app: FastAPI, owner: dict[str, str]) -> None:
    check = service.require_role(Role.VIEWER)
    with app.state.session_factory() as session, pytest.raises(NotFound):
        check(
            workspace_id=uuid.uuid4(), user=UserOut.model_validate(owner), session=session, request=_request()
        )
