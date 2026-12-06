"""Saving, editing and deleting stories."""

import io

from conftest import form_error, page


def write(client, **fields):
    data = {"title": "Dad's terrible jokes", "story": "Every car ride came with one.\n\nMom pretended not to laugh.",
            "when": "1990s", "place": "Minneapolis", "about": ["thomas"]}
    data.update(fields)
    return client.post("/write", data=data, content_type="multipart/form-data")


def test_writing_a_story(daniel):
    response = write(daniel)
    assert response.headers["Location"] == "/stories/dad-s-terrible-jokes"
    story = page(daniel.get("/stories/dad-s-terrible-jokes"))
    assert "Written by" in story and "his son" in story
    assert story.count("<p>Every") == 1 and story.count("<p>Mom") == 1
    assert "Dad&#39;s terrible jokes" in page(daniel.get("/relatives/thomas"))


def test_a_story_needs_a_title_and_a_person(daniel):
    assert "title" in form_error(write(daniel, title=""))
    assert "at least one person" in form_error(write(daniel, about=[]))


def test_fake_photos_are_refused(daniel):
    response = write(daniel, photo=(io.BytesIO(b"not really an image"), "photo.jpg"))
    assert "isn't an image" in form_error(response)


def test_the_teller_can_edit_their_story(daniel):
    write(daniel)
    form = page(daniel.get("/stories/dad-s-terrible-jokes/edit"))
    assert "Every car ride came with one." in form

    response = daniel.post("/stories/dad-s-terrible-jokes/edit", data={
        "title": "Dad's best jokes", "story": "Only the good ones.", "when": "1995", "about": ["thomas", "anne"]})
    assert response.status_code == 302
    story = page(daniel.get("/stories/dad-s-terrible-jokes"))
    assert "Dad&#39;s best jokes" in story and "Only the good ones." in story
    assert "Dad&#39;s best jokes" in page(daniel.get("/relatives/anne"))


def test_storytellers_cant_edit_other_peoples_stories(daniel):
    assert daniel.get("/stories/ruths-first-winter/edit").status_code == 403
    assert daniel.post("/stories/ruths-first-winter/delete").status_code == 403
    assert 'href="/stories/ruths-first-winter/edit"' not in page(daniel.get("/stories/ruths-first-winter"))


def test_keepers_can_edit_any_story_in_their_tree(thomas):
    assert 'href="/stories/ruths-first-winter/edit"' in page(thomas.get("/stories/ruths-first-winter"))
    response = thomas.post("/stories/ruths-first-winter/edit", data={
        "title": "Ruth's first winter", "story": "Shorter now.", "about": ["ruth"]})
    assert response.status_code == 302
    assert "Shorter now." in page(thomas.get("/stories/ruths-first-winter"))


def test_deleting_asks_first_then_removes_the_story(thomas):
    confirm = thomas.get("/stories/leaving-boston/delete")
    assert "can't be undone" in page(confirm)
    assert "Leaving Boston" in page(thomas.get("/stories"))

    response = thomas.post("/stories/leaving-boston/delete")
    assert response.headers["Location"] == "/relatives/margaret"
    assert thomas.get("/stories/leaving-boston").status_code == 404
    assert "Leaving Boston" not in page(thomas.get("/stories"))
    # the map journey and timeline event it linked to are still there, just not linked
    assert "The Sullivans drive west from Boston" in page(thomas.get("/map"))
    assert "The family leaves Boston" in page(thomas.get("/timeline"))


def test_deleting_removes_the_uploaded_recording(daniel, app):
    import memories
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
    # told by Daniel himself, so he's allowed to delete it
    daniel.post("/add-memory", data={"storyteller": "me", "title": "The ice storm", "about": ["henry"],
                                     "audio": (io.BytesIO(wav), "storm.wav")}, content_type="multipart/form-data")
    assert len(list(memories.UPLOAD_DIR.iterdir())) == 1

    daniel.post("/stories/the-ice-storm/delete")
    assert list(memories.UPLOAD_DIR.iterdir()) == []
