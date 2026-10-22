from conftest import NIDA, OWNER_A

from app.deps import COOKIE


def test_signup_creates_school_and_owner(world, client):
    r = client.post(
        "/api/v1/auth/signup",
        json={
            "school_name": "Bangna Brainy",
            "full_name": "Kru New",
            "email": "new@bangna.example.com",
            "password": "longenough",
            "promptpay_id": "081-234-5678",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["active_school"]["role"] == "owner"
    assert client.get("/api/v1/school").json()["promptpay_id"] == "0812345678"
    # Brand-new school starts empty, even though two demo schools exist.
    assert client.get("/api/v1/students").json()["total"] == 0


def test_signup_rejects_duplicate_email_and_weak_input(world, client):
    body = {"school_name": "X School", "full_name": "X", "email": OWNER_A, "password": "longenough"}
    r = client.post("/api/v1/auth/signup", json=body)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"
    r = client.post(
        "/api/v1/auth/signup", json={**body, "email": "x@example.com", "password": "short"}
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_login_me_logout(world, client):
    assert client.get("/api/v1/auth/me").status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": OWNER_A, "password": "demo1234"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/v1/auth/me").json()["user"]["email"] == OWNER_A
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_stolen_cookie_dies_on_logout(world, login):
    c = login(NIDA)
    token = c.cookies[COOKIE]
    c.post("/api/v1/auth/logout")
    c.cookies.set(COOKIE, token)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(world, client):
    a = client.post("/api/v1/auth/login", json={"email": OWNER_A, "password": "nope-nope"})
    b = client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "nope"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_rate_limit(world, client):
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": NIDA, "password": "wrong-pass"})
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": NIDA, "password": "demo1234"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "too_many_attempts"
    assert r.headers["retry-after"] == "900"
    # Other accounts from the same IP are unaffected.
    r = client.post("/api/v1/auth/login", json={"email": OWNER_A, "password": "demo1234"})
    assert r.status_code == 200


def test_invite_new_user_flow(world, login, client):
    owner = login(OWNER_A)
    r = owner.post("/api/v1/invites", json={"email": "kru.new@example.com", "role": "teacher"})
    assert r.status_code == 201
    token = r.json()["invite_url"].rsplit("/", 1)[1]

    preview = client.get(f"/api/v1/invites/{token}").json()
    assert preview == {
        "school_name": "Sukhumvit Tutoring Center",
        "email": "kru.new@example.com",
        "role": "teacher",
        "has_account": False,
    }
    r = client.post(
        f"/api/v1/invites/{token}/accept", json={"password": "longenough", "full_name": "Kru New"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["active_school"]["role"] == "teacher"
    # Single use.
    assert client.get(f"/api/v1/invites/{token}").status_code == 404


def test_invite_existing_user_requires_their_password(world, login, client):
    owner_b = login("owner@chiangmai.example.com")
    token = (
        owner_b.post("/api/v1/invites", json={"email": NIDA, "role": "parent"})
        .json()["invite_url"]
        .rsplit("/", 1)[1]
    )
    r = client.post(f"/api/v1/invites/{token}/accept", json={"password": "wrong-password"})
    assert r.status_code == 401
    r = client.post(f"/api/v1/invites/{token}/accept", json={"password": "demo1234"})
    assert r.status_code == 200
    assert len(r.json()["schools"]) == 2


def test_tampered_invite_token_is_rejected(world, login, client):
    token = (
        login(OWNER_A)
        .post("/api/v1/invites", json={"email": "x@example.com", "role": "parent"})
        .json()["invite_url"]
        .rsplit("/", 1)[1]
    )
    # Swap the school id prefix for School B's: the hash no longer matches anything there.
    forged = f"{world['b'].tenant_id}.{token.split('.', 1)[1]}"
    assert client.get(f"/api/v1/invites/{forged}").status_code == 404
    assert client.get("/api/v1/invites/not-a-token").status_code == 404


def test_cannot_invite_existing_member(world, login):
    r = login(OWNER_A).post("/api/v1/invites", json={"email": NIDA, "role": "parent"})
    assert r.status_code == 409


def test_error_shape_is_consistent(world, client):
    for r in (
        client.get("/api/v1/auth/me"),
        client.get("/api/v1/nope"),
        client.post("/api/v1/auth/login", json={}),
    ):
        assert set(r.json()["error"]) == {"code", "message", "details"}
