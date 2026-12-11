"""Listening to someone's life, missing recordings, and other versions of a story."""

import psycopg

from conftest import TEST_DATABASE_URL, page


def test_listening_to_someones_life(daniel):
    html = page(daniel.get("/relatives/ruth/listen"))
    # oldest first: 1952 before 1953
    assert html.index("Ruth&#39;s first winter up north") < html.index("The church choir")
    assert "Leaving Boston" not in html
    assert 'href="/relatives/ruth/listen"' in page(daniel.get("/relatives/ruth"))


def test_nothing_to_listen_to_goes_back_to_their_page(daniel):
    # Thomas only has written stories and photos
    assert daniel.get("/relatives/thomas/listen").headers["Location"] == "/relatives/thomas"


def test_listening_is_private(stranger):
    assert stranger.get("/relatives/ruth/listen").status_code == 404


def test_a_missing_recording_is_explained(daniel):
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute("UPDATE stories SET audio = 'uploads/gone.webm' WHERE id = 'ruths-first-winter'")
    html = page(daniel.get("/stories/ruths-first-winter"))
    assert "recording for this story is missing" in html
    assert "<audio" not in html and "js/story.js" not in html
    assert "recording for this story is missing" in page(daniel.get("/relatives/ruth/listen"))


def test_the_share_button_doesnt_take_over_edit(thomas):
    html = page(thomas.get("/relatives/ruth"))
    assert '<button class="pill" type="button" data-share hidden>Share</button>' in html
    assert 'class="pill" href="/relatives/ruth/edit"' in html
    assert "/relatives/ruth/share" not in html


def test_remembering_it_differently(daniel):
    form = page(daniel.get("/add-memory?about=ruth&reply=ruths-first-winter"))
    assert "Your version of <strong>Ruth&#39;s first winter up north</strong>" in form

    response = daniel.post("/add-memory", data={
        "storyteller": "me", "about": ["ruth"], "reply": "ruths-first-winter",
        "title": "Grandma's version of that winter", "transcript": "She always said it wasn't that cold."})
    new = response.headers["Location"]
    assert "Ruth&#39;s first winter up north" in page(daniel.get(new)).split("Other versions")[1]
    assert "Grandma&#39;s version" in page(daniel.get("/stories/ruths-first-winter")).split("Other versions")[1]


def test_replying_to_a_story_you_cant_see_is_ignored(stranger):
    response = stranger.post("/add-memory", data={
        "storyteller": "me", "about": ["rosa"], "reply": "ruths-first-winter",
        "title": "Sneaky", "transcript": "Trying to link to another family."})
    assert "Other versions" not in page(stranger.get(response.headers["Location"]))
