"""Keeping a tree up to date: the timeline, the map, the shoebox and the tree's settings."""

import io
import json
import re
import zipfile

import psycopg

from conftest import TEST_DATABASE_URL, form_error, page

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32


# ---------- Timeline ----------

def test_keepers_add_change_and_remove_moments(thomas):
    response = thomas.post("/timeline/add", data={"title": "The farm is sold", "year": "1979",
                                                  "side": "miller", "note": "Walter's last harvest"})
    assert response.headers["Location"] == "/timeline"
    timeline = page(thomas.get("/timeline"))
    assert "The farm is sold" in timeline and "Walter&#39;s last harvest" in timeline

    event_id = re.search(r'/timeline/events/(\d+)/edit" aria-label="Edit The farm is sold"', timeline).group(1)
    thomas.post(f"/timeline/events/{event_id}/edit", data={"title": "The farm is sold", "year": "1980",
                                                          "story": "lawn-mower"})
    timeline = page(thomas.get("/timeline"))
    assert '<time datetime="1980">1980</time>' in timeline
    assert re.search(r'href="/stories/lawn-mower">The farm is sold', timeline)

    # removing asks first
    assert "Remove The farm is sold from the timeline?" in page(thomas.get(f"/timeline/events/{event_id}/delete"))
    assert "The farm is sold" in page(thomas.get("/timeline"))
    thomas.post(f"/timeline/events/{event_id}/delete")
    assert "The farm is sold" not in page(thomas.get("/timeline"))


def test_moments_need_a_title_and_a_real_year(thomas):
    assert "Say what happened" in form_error(thomas.post("/timeline/add", data={"title": "", "year": "1950"}))
    assert "four digits" in form_error(thomas.post("/timeline/add", data={"title": "Moving day", "year": "3020"}))


def test_storytellers_and_strangers_cant_change_the_timeline(daniel, stranger, thomas):
    assert "Add a moment" not in page(daniel.get("/timeline"))
    assert daniel.post("/timeline/add", data={"title": "Hi", "year": "1950"}).status_code == 403
    event_id = re.search(r"/timeline/events/(\d+)/edit", page(thomas.get("/timeline"))).group(1)
    assert daniel.post(f"/timeline/events/{event_id}/delete").status_code == 403
    assert stranger.get(f"/timeline/events/{event_id}/edit").status_code == 404


def test_a_new_family_adds_its_own_moments(stranger):
    stranger.post("/timeline/add", data={"title": "Rosa starts college", "year": "2019"})
    assert "Rosa starts college" in page(stranger.get("/timeline"))


# ---------- Map ----------

def test_pinning_a_place_and_drawing_a_journey(thomas):
    response = thomas.post("/map/places/add", data={"name": "Galway, Ireland", "lat": "53.2707",
                                                   "lng": "-9.0568", "years": "1850s"})
    assert response.headers["Location"] == "/map#place-galway-ireland"
    thomas.post("/map/journeys/add", data={"from": "galway-ireland", "to": "boston", "year": "1880",
                                           "text": "The Keanes cross to Boston"})

    html = page(thomas.get("/map"))
    data = json.loads(re.search(r'data-map="([^"]+)"', html).group(1).replace("&#34;", '"').replace("&quot;", '"'))
    assert any(p["id"] == "galway-ireland" and p["lat"] == 53.2707 for p in data["pins"])
    assert "The Keanes cross to Boston" in html
    # Galway to Boston is about 2,880 miles over the sea
    assert re.search(r"Galway to Boston, about 2,8\d\d miles", html)

    # removing it asks first
    journey_id = max(int(i) for i in re.findall(r"/map/journeys/(\d+)/edit", html))   # the newest one
    assert "Remove this journey from the map?" in page(thomas.get(f"/map/journeys/{journey_id}/delete"))
    thomas.post(f"/map/journeys/{journey_id}/delete")
    assert "The Keanes cross to Boston" not in page(thomas.get("/map"))


def test_miles_are_worked_out_from_the_pins(thomas):
    # the three sample journeys add up to about 4,500 miles
    assert re.search(r"about 4,[45]00 miles", page(thomas.get("/map")))


def test_places_from_stories_can_be_pinned_later(thomas):
    thomas.post("/write", data={"title": "Duluth summers", "story": "The lake was cold.", "about": ["thomas"],
                                "place": "Duluth, Minnesota"})
    html = page(thomas.get("/map"))
    assert "Duluth, Minnesota" in html and "Pin it on the map" in html
    thomas.post("/map/places/duluth-minnesota/edit", data={"name": "Duluth, Minnesota", "lat": "46.7867",
                                                         "lng": "-92.1005"})
    assert "Pin it on the map" not in page(thomas.get("/map"))


def test_pins_must_be_on_the_earth(thomas):
    assert "off the map" in form_error(thomas.post("/map/places/add", data={"name": "Nowhere", "lat": "95", "lng": "0"}))
    assert "both" in form_error(thomas.post("/map/places/add", data={"name": "Halfway", "lat": "40", "lng": ""}))
    assert "two different places" in form_error(thomas.post(
        "/map/journeys/add", data={"from": "boston", "to": "boston", "year": "1950", "text": "Round trip"}))


def test_removing_a_place_takes_its_journeys(thomas):
    thomas.post("/map/places/boston/delete")
    html = page(thomas.get("/map"))
    assert "Boston, Massachusetts" not in html
    assert "The Sullivans drive west from Boston" not in html
    # the story that happened there stays
    assert thomas.get("/stories/leaving-boston").status_code == 200


def test_only_keepers_and_editors_change_the_map(daniel, stranger):
    assert "Add a place" not in page(daniel.get("/map"))
    assert daniel.post("/map/places/add", data={"name": "Paris", "lat": "48.85", "lng": "2.35"}).status_code == 403
    assert daniel.get("/map/places/boston/edit").status_code == 403
    assert stranger.get("/map/places/boston/edit").status_code == 404


def test_the_map_can_load_its_tiles_and_town_search(daniel):
    policy = daniel.get("/map").headers["Content-Security-Policy"]
    assert "https://tile.openstreetmap.org" in policy
    assert "https://nominatim.openstreetmap.org" in policy


# ---------- Shoebox ----------

def test_keepers_edit_and_remove_shoebox_items(thomas):
    record = page(thomas.get("/records/ruth-ticket"))
    assert "/records/ruth-ticket/edit" in record

    thomas.post("/records/ruth-ticket/edit", data={
        "title": "Train ticket to Minneapolis", "kind": "record", "year": "1952", "people": "Ruth",
        "waiting": "The ticket shows the day Ruth left home.",
        "image": (io.BytesIO(PNG), "ticket.png")}, content_type="multipart/form-data")
    record = page(thomas.get("/records/ruth-ticket"))
    assert "Train ticket to Minneapolis" in record
    assert re.search(r'src="/media/[^"]+\.png"', record)

    assert "Remove" in page(thomas.get("/records/ruth-ticket/delete"))
    assert thomas.post("/records/ruth-ticket/delete").headers["Location"] == "/archive"
    assert thomas.get("/records/ruth-ticket").status_code == 404
    # the story that drew on it stays
    assert thomas.get("/stories/ruths-first-winter").status_code == 200


def test_storytellers_add_to_the_shoebox_but_dont_edit_it(daniel):
    assert "/records/ruth-ticket/edit" not in page(daniel.get("/records/ruth-ticket"))
    assert daniel.post("/records/ruth-ticket/delete").status_code == 403


# ---------- Stories stay with their tree ----------

def test_a_story_stays_in_the_tree_it_was_shared_in(daniel, thomas):
    # Daniel is in both trees; Thomas only in the Millers'
    daniel.get("/tree?family=sullivan")
    response = daniel.post("/write", data={"title": "Uncle Henry's boat", "story": "It leaked.", "about": ["henry"]})
    story_url = response.headers["Location"]

    assert daniel.get(story_url).status_code == 200
    assert thomas.get(story_url).status_code == 404
    assert "Uncle Henry" not in page(thomas.get("/relatives/henry"))

    with zipfile.ZipFile(io.BytesIO(thomas.get("/family/download").data)) as z:
        assert not any("henry-s-boat" in name for name in z.namelist())


# ---------- Tree settings ----------

def test_keepers_rename_the_tree(thomas, daniel):
    thomas.post("/family/rename", data={"name": "The Miller-Sullivan Family"})
    assert "The Miller-Sullivan Family" in page(daniel.get("/tree?family=miller"))
    assert daniel.post("/family/rename", data={"name": "Mine now"}).status_code == 403


def test_keepers_choose_the_interview_questions(thomas, daniel):
    thomas.post("/family/questions", data={"questions": "What was the farm like?\n\nWho taught you to fish?"})
    recorder = page(daniel.get("/add-memory"))
    assert "What was the farm like?" in recorder and "Question 1 of 2" in recorder

    thomas.post("/family/questions", data={"reset": "1"})
    assert "Where did you grow up?" in page(daniel.get("/add-memory"))
    assert daniel.post("/family/questions", data={"questions": "Hi?"}).status_code == 403


def test_invite_links_use_this_sites_address(daniel):
    html = page(daniel.get("/family"))
    assert 'value="http://localhost/join?code=MILLER-' in html
    assert "branchspoken.com" not in html


# ---------- Recordings ----------

def test_a_recording_is_kept_when_the_form_has_a_problem(daniel, thomas):
    response = daniel.post("/add-memory", data={
        "storyteller": "henry", "title": "", "about": ["henry"], "duration": "90",
        "audio": (io.BytesIO(WAV), "storm.wav")}, content_type="multipart/form-data")
    html = page(response)
    assert "Your recording is saved" in html
    kept = re.search(r'name="kept_audio" value="([^"]+)"', html).group(1)
    audio = re.search(r'<audio controls src="([^"]+)"', html).group(1)
    assert daniel.get(audio).status_code == 200
    assert thomas.get(audio).status_code == 404

    response = daniel.post("/add-memory", data={
        "storyteller": "henry", "title": "The ice storm", "about": ["henry"], "duration": "90",
        "kept_audio": kept}, content_type="multipart/form-data")
    story = page(daniel.get(response.headers["Location"]))
    assert f'src="{audio}"' in story and "1 min 30 sec" in story


def test_someone_elses_recording_cant_be_claimed(daniel, thomas):
    response = daniel.post("/add-memory", data={
        "storyteller": "henry", "title": "", "about": ["henry"],
        "audio": (io.BytesIO(WAV), "storm.wav")}, content_type="multipart/form-data")
    kept = re.search(r'name="kept_audio" value="([^"]+)"', page(response)).group(1)
    response = thomas.post("/add-memory", data={"storyteller": "me", "title": "Mine", "about": ["thomas"],
                                                "kept_audio": kept}, content_type="multipart/form-data")
    assert "Record something" in form_error(response)


def test_editing_replaces_or_removes_a_recording(daniel):
    response = daniel.post("/add-memory", data={
        "storyteller": "me", "title": "The ice storm", "about": ["henry"],
        "audio": (io.BytesIO(WAV), "storm.wav")}, content_type="multipart/form-data")
    story_id = response.headers["Location"].rsplit("/", 1)[1]

    daniel.post(f"/stories/{story_id}/edit", data={"title": "The ice storm", "story": "Trees came down.",
                                                   "about": ["henry"], "remove_audio": "1"})
    html = page(daniel.get(f"/stories/{story_id}"))
    assert "<audio" not in html and "Trees came down." in html

    daniel.post(f"/stories/{story_id}/edit", data={
        "title": "The ice storm", "story": "Trees came down.", "about": ["henry"], "duration": "200",
        "audio": (io.BytesIO(WAV), "again.wav")}, content_type="multipart/form-data")
    assert "3 min 20 sec" in page(daniel.get(f"/stories/{story_id}"))


def test_the_recorder_asks_for_the_reply_only_once(daniel):
    html = page(daniel.get("/add-memory?reply=lawn-mower"))
    assert html.count('name="reply"') == 1


# ---------- Missing pictures ----------

def test_missing_pictures_fall_back_gracefully(daniel):
    # the sample family has no portraits, and a story's photo can go missing
    profile = page(daniel.get("/relatives/ruth"))
    assert "portrait-initials" in profile and "images/ruth.jpg" not in profile
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute("UPDATE stories SET photo = 'uploads/gone.jpg' WHERE id = 'ruths-first-winter'")
    story = page(daniel.get("/stories/ruths-first-winter"))
    assert "The photo for this story is missing" in story and "gone.jpg" not in story


def test_the_sample_pictures_are_included(daniel):
    story = page(daniel.get("/stories/ruths-first-winter"))
    assert "images/train-ticket.jpg" in story
    assert "images/archive/sullivan-wedding.jpg" in page(daniel.get("/archive"))


def test_the_welcome_page_has_its_picture(client):
    assert "/static/images/welcome.jpg" in page(client.get("/"))
    assert client.get("/static/images/welcome.jpg").status_code == 200
