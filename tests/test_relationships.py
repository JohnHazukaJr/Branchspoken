"""The relationship words worked out from the family tree."""

import pytest

import family as fam


@pytest.fixture
def as_daniel(app):
    with app.test_request_context():
        fam.refresh("daniel")
        yield fam


@pytest.mark.parametrize("person, expected", [
    ("thomas", "Your father"),
    ("claire", "Your sister"),
    ("ruth", "Your grandmother · father's side"),
    ("henry", "Your grandfather · mother's side"),
    ("carol", "Your aunt · father's side"),
    ("patrick", "Your uncle · mother's side"),
    ("emily", "Your cousin · father's side"),
    ("sean", "Your cousin · mother's side"),
    ("daniel", "This is you"),
])
def test_relationships_from_daniel(as_daniel, person, expected):
    assert as_daniel.relation_to_viewer(person) == expected


def test_in_laws(as_daniel):
    assert as_daniel.relation("thomas", "henry") == ("father-in-law", None)
    assert as_daniel.relation("henry", "thomas") == ("son-in-law", None)


def test_storyteller_bylines(as_daniel):
    story = as_daniel.get_story("ruths-first-winter")
    assert story["verb"] == "Told by"
    assert story["teller_role"] == "her daughter"

    record = as_daniel.get_story("born-in-springfield")
    assert record["narrated"] == "Narrated from her birth record"
