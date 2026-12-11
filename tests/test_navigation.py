"""Finding your way around: home, the account menu, installing it, and taking your stories with you."""

import io
import json
import re
import zipfile

import psycopg

import memories
from conftest import TEST_DATABASE_URL, page


def test_every_signed_in_page_has_home_and_the_account_menu(daniel):
    for url in ["/tree", "/stories", "/family", "/map", "/timeline", "/archive",
                "/relatives/ruth", "/account", "/add-memory"]:
        html = page(daniel.get(url))
        assert 'class="brand" href="/"' in html, url
        assert 'class="account-menu"' in html, url
        assert 'action="/logout"' in html, url


def test_signed_out_pages_lead_home_too(client):
    assert 'class="brand" href="/"' in page(client.get("/login"))
    assert 'href="/login">Sign in' in page(client.get("/signup"))
    # the welcome page is home already
    assert 'class="topbar"' not in page(client.get("/"))


def test_it_can_be_added_to_a_home_screen(client):
    assert 'rel="manifest"' in page(client.get("/"))
    manifest = json.loads(client.get("/static/manifest.webmanifest").get_data())
    assert manifest["display"] == "standalone"
    assert client.get(manifest["icons"][0]["src"]).status_code == 200


def test_downloading_the_family(thomas):
    response = thomas.get("/family/download")
    assert response.status_code == 200
    assert response.mimetype == "application/zip"
    assert "attachment" in response.headers["Content-Disposition"]

    z = zipfile.ZipFile(io.BytesIO(response.get_data()))
    names = z.namelist()
    for expected in ["README.txt", "people.csv", "archive.csv", "family.json"]:
        assert expected in names
    data = json.loads(z.read("family.json"))
    assert data["family"]
    assert any(p["first_name"] == "Ruth" for p in data["people"])
    assert data["stories"] and all(n in names for s in data["stories"] for n in [s["recording"]] if n)
    # the sample recordings and scans aren't in the repo, so they're listed as missing
    assert "couldn't be found" in z.read("README.txt").decode()


def test_the_download_includes_uploaded_files(thomas):
    folder = memories.UPLOAD_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ruth-portrait.jpg").write_bytes(b"photo bytes")
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute("UPDATE people SET photo = 'uploads/ruth-portrait.jpg' WHERE id = 'ruth'")

    z = zipfile.ZipFile(io.BytesIO(thomas.get("/family/download").get_data()))
    ruth = next(p for p in json.loads(z.read("family.json"))["people"] if p["first_name"] == "Ruth")
    assert z.read(ruth["photo"]) == b"photo bytes"


def test_the_download_only_has_your_own_trees(app, stranger):
    z = zipfile.ZipFile(io.BytesIO(stranger.get("/family/download").get_data()))
    data = json.loads(z.read("family.json"))
    assert [p["first_name"] for p in data["people"]] == ["Rosa"]
    assert data["stories"] == [] and data["archive"] == []


def test_signed_out_visitors_cant_download(client):
    assert client.get("/family/download").status_code == 302


def test_counts_say_one_story_not_one_stories(stranger):
    html = page(stranger.get("/stories"))
    assert "0 stories, 0 storytellers" in html
    assert "1 person tending this tree" in page(stranger.get("/family"))


def test_the_tab_for_a_section_stays_lit_inside_it(daniel):
    assert re.search(r'href="/tree" aria-current="page"', page(daniel.get("/tree")))
    assert re.search(r'href="/tree" aria-current="true"', page(daniel.get("/relatives/ruth")))
    assert re.search(r'href="/stories" aria-current="true"', page(daniel.get("/archive")))


def test_the_join_page_shows_how_big_the_tree_is(client):
    html = page(client.get("/join?code=MILLER-K7QF-29XD"))
    assert re.search(r"\d+ people &middot; [1-9]\d* stor", html)


def test_latest_stories_come_from_different_branches(daniel):
    import family as fam
    from app import app
    with app.test_request_context():
        fam.refresh("daniel")
        tree = fam.family_tree("miller")
        assert len(tree["latest"]) == 3
        assert len({s["id"] for s in tree["latest"]}) == 3
