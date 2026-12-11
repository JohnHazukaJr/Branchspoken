"""Shared setup for the tests.

The tests use their own database, branchspoken_test, and reset it to the
sample family before every test. Create it once with:

    psql -U postgres -c "CREATE DATABASE branchspoken_test OWNER branchspoken;"
"""

import os
import re
import sys
from pathlib import Path

import psycopg
import pytest

# use the test database before the app reads its settings
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://branchspoken:branchspoken@localhost:5432/branchspoken_test")
if not TEST_DATABASE_URL.rstrip("/").endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL must point at a database ending in _test, the tests wipe it.")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("SECRET_KEY", "tests-only-secret")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import memories  # noqa: E402
import seed  # noqa: E402
from app import app as flask_app  # noqa: E402
from app import limiter  # noqa: E402

PASSWORD = "family-stories"


@pytest.fixture(autouse=True)
def sample_family():
    """Every test starts from the sample family."""
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        seed.seed(conn)


@pytest.fixture
def app(tmp_path, monkeypatch):
    # CSRF and rate limits get their own tests, so the rest don't need tokens
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    limiter.enabled = False
    # uploads go to a temporary folder, not the real uploads/
    monkeypatch.setattr(memories, "UPLOAD_DIR", tmp_path / "uploads")
    yield flask_app
    flask_app.config.update(WTF_CSRF_ENABLED=True)
    limiter.enabled = True


def sign_in(client, email, password=PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


@pytest.fixture
def client(app):
    """Someone who isn't signed in."""
    return app.test_client()


@pytest.fixture
def daniel(app):
    """Daniel, a Storyteller in the Miller and Sullivan trees."""
    c = app.test_client()
    sign_in(c, "daniel@example.com")
    return c


@pytest.fixture
def thomas(app):
    """Thomas, Daniel's father and Keeper of the Miller tree."""
    c = app.test_client()
    sign_in(c, "thomas@example.com")
    return c


@pytest.fixture
def stranger(app):
    """Someone who signed up with their own tree and isn't part of the sample family."""
    c = app.test_client()
    c.post("/signup", data={"first_name": "Rosa", "last_name": "Lund", "birth_year": "2001",
                            "email": "rosa@example.com", "password": "long-enough-1",
                            "tree_name": "The Lund Family"})
    return c


def page(response):
    return response.get_data(as_text=True)


def eyebrow(client, person_id):
    """The 'Your grandmother · father's side' line on a profile."""
    match = re.search(r'<p class="eyebrow">(.*?)</p>', page(client.get(f"/relatives/{person_id}")))
    return match.group(1).replace("&#39;", "'") if match else None


def form_error(response):
    match = re.search(r'class="form-error"[^>]*>(.*?)</p>', page(response))
    return match.group(1).replace("&#39;", "'") if match else None


def sent_invite(response_or_html):
    """(code, invite token, path) from the invite message shown after sending an invite."""
    html = response_or_html if isinstance(response_or_html, str) else page(response_or_html)
    message = html.split('<textarea id="invite-message"')[1].split("</textarea>")[0]
    path = re.search(r"http://localhost(/join\?code=[^\s<]+)", message).group(1).replace("&amp;", "&")
    code = re.search(r"code=([A-Z0-9-]+)", path).group(1)
    token = re.search(r"invite=([\w-]+)", path).group(1)
    return code, token, path
