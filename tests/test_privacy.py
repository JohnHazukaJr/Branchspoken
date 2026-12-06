"""Families only see their own people, stories and records."""

import io
import re

import pytest

from conftest import page

FAMILY_PAGES = ["/relatives/ruth", "/stories/ruths-first-winter", "/records/ruth-ticket"]


@pytest.mark.parametrize("path", FAMILY_PAGES)
def test_family_members_can_see_family_pages(daniel, path):
    assert daniel.get(path).status_code == 200


@pytest.mark.parametrize("path", FAMILY_PAGES + ["/relatives/ruth/edit", "/stories/ruths-first-winter/edit"])
def test_strangers_get_not_found(stranger, path):
    assert stranger.get(path).status_code == 404


def test_strangers_see_none_of_the_sample_family(stranger):
    assert "Ruth" not in page(stranger.get("/stories"))
    assert "Walter" not in page(stranger.get("/timeline"))
    assert "Boston" not in page(stranger.get("/map"))
    assert "Train ticket" not in page(stranger.get("/archive"))


def test_strangers_cant_tag_the_family_in_their_stories(stranger, daniel):
    response = stranger.post("/write", data={"title": "Sneaky", "story": "Hello.", "about": ["rosa", "ruth"],
                                             "record": "ruth-ticket"})
    assert response.status_code == 302
    assert "Sneaky" not in page(daniel.get("/relatives/ruth"))
    assert "Sneaky" not in page(daniel.get("/records/ruth-ticket"))


def test_uploads_are_only_for_the_family(daniel, stranger, client):
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
    response = daniel.post("/add-memory", data={
        "storyteller": "henry", "title": "The ice storm", "about": ["henry"], "duration": "60",
        "audio": (io.BytesIO(wav), "storm.webm")}, content_type="multipart/form-data")
    audio = re.search(r'<audio controls src="([^"]+)"', page(daniel.get(response.headers["Location"]))).group(1)

    assert daniel.get(audio).status_code == 200
    assert stranger.get(audio).status_code == 404
    assert client.get(audio).status_code == 302
