"""CSRF tokens, rate limits, invite codes and security headers."""

import re

import pytest

from app import limiter
from conftest import PASSWORD, page


@pytest.fixture
def with_csrf(app):
    app.config.update(WTF_CSRF_ENABLED=True)
    yield app


def token(client, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', page(client.get(path))).group(1)


def test_forms_without_a_csrf_token_are_refused(with_csrf):
    client = with_csrf.test_client()
    response = client.post("/login", data={"email": "daniel@example.com", "password": "family-stories"})
    assert response.status_code == 400
    assert "That form expired" in page(response)


def test_forms_with_a_csrf_token_work(with_csrf):
    client = with_csrf.test_client()
    response = client.post("/login", data={"email": "daniel@example.com", "password": "family-stories",
                                           "csrf_token": token(client, "/login")})
    assert response.headers["Location"] == "/tree"


def test_guessing_passwords_gets_blocked(app):
    limiter.enabled = True
    limiter.reset()
    client = app.test_client()
    codes = [client.post("/login", data={"email": "daniel@example.com", "password": f"guess{i}"}).status_code
             for i in range(12)]
    assert codes[:10] == [200] * 10
    assert codes[10:] == [429, 429]


def test_security_headers(client):
    headers = client.get("/login").headers
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_only_the_keeper_can_replace_the_invite_code(thomas, daniel):
    assert daniel.post("/family/new-invite-code").status_code == 403

    old = re.search(r"join\?code=([A-Z0-9-]+)", page(thomas.get("/family"))).group(1)
    thomas.post("/family/new-invite-code")
    new = re.search(r"join\?code=([A-Z0-9-]+)", page(thomas.get("/family"))).group(1)
    assert new != old and re.fullmatch(r"MILLER-[A-Z0-9]{4}-[A-Z0-9]{4}", new)


def test_only_the_sender_or_keeper_can_cancel_an_invite(daniel, thomas):
    # Anne invited Patrick, so Daniel can't cancel it but Thomas (the Keeper) can
    assert daniel.post("/family/invites/patrick/cancel").status_code == 404
    assert thomas.post("/family/invites/patrick/cancel").status_code == 302
    assert "Patrick Sullivan" not in page(thomas.get("/family"))


@pytest.mark.parametrize("target", ["/\\evil.example", "//evil.example", "https://evil.example/", "/\\/evil.example",
                                    "javascript:alert(1)", "/\t/evil.example"])
def test_signing_in_never_sends_people_off_the_site(client, target):
    response = client.post("/login", data={"email": "daniel@example.com", "password": PASSWORD, "next": target})
    assert response.headers["Location"] == "/tree"


def test_signing_in_returns_to_the_page_asked_for(client):
    response = client.post("/login", data={"email": "daniel@example.com", "password": PASSWORD,
                                           "next": "/relatives/ruth"})
    assert response.headers["Location"] == "/relatives/ruth"


def test_stories_only_tag_people_from_their_own_tree(daniel):
    # Ruth is on the Miller tree, not the Sullivan one
    daniel.get("/tree?family=sullivan")
    assert 'id="about-ruth"' not in page(daniel.get("/write"))
    assert 'id="about-henry"' in page(daniel.get("/write"))
    response = daniel.post("/write", data={"title": "Grandpa's garden", "story": "Tomatoes everywhere.",
                                           "about": ["henry", "ruth"]})
    story = page(daniel.get(response.headers["Location"]))
    assert "Henry" in story and "Ruth" not in story


def test_spreadsheets_never_run_names_as_formulas():
    import export
    assert export._cells(["=HYPERLINK(\"x\")", "+1", "-1", "@SUM(A1)", "Ruth", 1912]) == \
        ["'=HYPERLINK(\"x\")", "'+1", "'-1", "'@SUM(A1)", "Ruth", 1912]


def test_each_request_reads_only_the_viewers_trees(app, stranger):
    import family as fam
    with app.test_request_context():
        state = fam.refresh("rosa")
        assert set(state.families) == {"the-lund-family"}
        assert "ruth" not in state.people and not state.stories
        state = fam.refresh(None)
        assert not state.people and not state.families


def test_https_pages_ask_browsers_to_stay_on_https(client):
    assert "Strict-Transport-Security" in client.get("/", base_url="https://localhost").headers
    assert "Strict-Transport-Security" not in client.get("/").headers
