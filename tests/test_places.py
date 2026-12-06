"""Where a story happened: matching the family's places, and adding new ones."""

from conftest import page
from test_stories import write


def test_a_known_place_is_matched(daniel):
    write(daniel, title="Moving day", place="boston, massachusetts")
    assert "Moving day" in page(daniel.get("/stories?place=boston"))


def test_a_new_place_is_added_to_the_map(daniel):
    write(daniel, title="Fishing on Lake Superior", place="Duluth, Minnesota", when="Summer 1988")
    html = page(daniel.get("/map"))
    sheet = html.split('class="sheet"')[1]
    assert "Duluth, Minnesota" in sheet and "1988" in sheet
    assert 'href="/stories?place=duluth-minnesota">1 story' in sheet
    # no spot on the drawn map yet, so no pin
    assert 'href="#duluth-minnesota"' not in html.split('class="sheet"')[0]
    assert "Fishing on Lake Superior" in page(daniel.get("/stories?place=duluth-minnesota"))


def test_places_stay_within_each_family(daniel, stranger):
    write(stranger, title="Our first apartment", place="Boston", about=["rosa"])
    # Rosa's Boston is her own, not the Millers' pin
    assert "Boston, Massachusetts" not in page(stranger.get("/map"))
    assert "Our first apartment" not in page(daniel.get("/stories?place=boston"))
    assert "Stories from Boston" not in page(daniel.get("/stories?place=boston-2"))
