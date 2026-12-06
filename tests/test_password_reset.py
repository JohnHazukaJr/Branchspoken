"""Forgot password: emailed links to choose a new one."""

import re

import psycopg
import pytest

import mail
from conftest import TEST_DATABASE_URL, form_error, page, sign_in


@pytest.fixture
def outbox(monkeypatch):
    """Emails the app sends, caught instead of printed."""
    sent = []
    monkeypatch.setattr(mail, "send", lambda to, subject, body: sent.append((to, body)))
    return sent


def reset_path(outbox):
    to, body = outbox[-1]
    return re.search(r"http://localhost(/reset-password/\S+)", body).group(1)


def test_resetting_a_forgotten_password(client, outbox):
    response = client.post("/forgot-password", data={"email": "Daniel@Example.com"})
    assert "Check your email" in page(response)
    assert outbox[0][0] == "Daniel@Example.com"
    link = reset_path(outbox)

    assert client.get(link).status_code == 200
    assert "at least 8" in form_error(client.post(link, data={"password": "short"}))
    assert client.post(link, data={"password": "a-brand-new-one"}).headers["Location"] == "/tree"

    # the new password works, the old one doesn't, and the link only works once
    new_client = client.application.test_client
    assert sign_in(new_client(), "daniel@example.com", "a-brand-new-one").headers["Location"] == "/tree"
    assert sign_in(new_client(), "daniel@example.com").status_code == 200   # shown the form again
    assert client.get(link).status_code == 404


def test_unknown_emails_get_the_same_answer(client, outbox):
    response = client.post("/forgot-password", data={"email": "nobody@example.com"})
    assert "Check your email" in page(response)
    assert outbox == []


def test_links_expire_after_an_hour(client, outbox):
    client.post("/forgot-password", data={"email": "daniel@example.com"})
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute("UPDATE users SET reset_expires = now() - interval '1 minute'")
    assert client.get(reset_path(outbox)).status_code == 404


def test_made_up_links_dont_work(client):
    assert client.get("/reset-password/not-a-real-token").status_code == 404
    assert client.post("/reset-password/not-a-real-token", data={"password": "whatever-123"}).status_code == 404
