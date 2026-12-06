"""Searching and filtering the stories page."""

import re

from conftest import page

ROW = re.compile(r'<li data-search="[^"]*"( hidden)?>\s*<article>.*?<h3><a [^>]*>(.*?)</a>', re.DOTALL)


def shown(client, query=""):
    """Titles of the stories left showing on /stories?query."""
    html = page(client.get(f"/stories?{query}"))
    return {title.replace("&#39;", "'") for hidden, title in ROW.findall(html) if not hidden}


def test_everything_shows_without_a_search(daniel):
    assert len(shown(daniel)) == 12
    assert "Showing all 12" in page(daniel.get("/stories"))


def test_searching_by_place(daniel):
    assert shown(daniel, "q=boston") == {"Mom's kitchen song", "Leaving Boston", "The wedding at St. Brigid's"}


def test_searching_finds_who_a_story_is_about(daniel):
    # Walter isn't named anywhere in the row, the story is told by Thomas
    assert shown(daniel, "q=Walter+1971") == {"Fixing the lawn mower"}


def test_filtering_by_type(daniel):
    voice = shown(daniel, "type=voice")
    assert len(voice) == 5 and "Leaving Boston" in voice
    assert shown(daniel, "type=photo&q=boston") == {"The wedding at St. Brigid's"}
    assert re.search(r'type=voice"\s*aria-current="page"', page(daniel.get("/stories?type=voice")))
    # a made-up type is ignored
    assert len(shown(daniel, "type=nonsense")) == 12


def test_nothing_matches(daniel):
    html = page(daniel.get("/stories?q=zzzz"))
    assert "0 matching stories" in html
    assert '<p class="empty-message">Nothing matches' in html


def test_search_only_covers_the_viewers_families(stranger):
    assert shown(stranger, "q=boston") == set()
