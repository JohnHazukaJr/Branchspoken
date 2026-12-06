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


# A made-up family with relationships the sample doesn't have.
#   Ada & Gus  ->  George (m), Grace (f)
#   George & Gwen -> Peter        Grace -> Paula -> Cora (married Carl) -> Kit
#   Peter & Mary -> Me, Sara        Peter & Eve -> Hal (half-brother)
#   Me & Wren (Wren's father Walt, his father Wilbur; Wren's son Will from before)
#   Me & Wren -> Kai -> Gia -> Gil        Sara -> Nell -> Nina
FAMILY = {
    "ada": ("f", [], "gus"), "gus": ("m", [], "ada"),
    "george": ("m", ["ada", "gus"], "gwen"), "gwen": ("f", [], "george"),
    "grace": ("f", ["ada", "gus"], None),
    "peter": ("m", ["george", "gwen"], "mary"), "mary": ("f", [], "peter"), "eve": ("f", [], None),
    "paula": ("f", ["grace"], None), "cora": ("f", ["paula"], "carl"), "carl": ("m", [], "cora"),
    "kit": ("m", ["cora", "carl"], None),
    "me": ("m", ["peter", "mary"], "wren"), "sara": ("f", ["peter", "mary"], None),
    "hal": ("m", ["peter", "eve"], None),
    "wilbur": ("m", [], None), "walt": ("m", ["wilbur"], None),
    "wren": ("f", ["walt"], "me"), "will": ("m", ["wren"], None),
    "kai": ("m", ["me", "wren"], None), "gia": ("f", ["kai"], None), "gil": ("m", ["gia"], None),
    "nell": ("f", ["sara"], None), "nina": ("f", ["nell"], None),
}


@pytest.fixture
def made_up(monkeypatch):
    people = {pid: {"first": pid.title(), "last": "Test", "sex": sex, "side": "both", "born": None,
                    "parents": parents, **({"spouse": spouse} if spouse else {})}
              for pid, (sex, parents, spouse) in FAMILY.items()}
    monkeypatch.setattr(fam, "PEOPLE", people)
    monkeypatch.setattr(fam, "_ANCESTORS", {})
    return fam


@pytest.mark.parametrize("from_id, to_id, expected", [
    ("me", "ada", ("great-grandmother", "father's side")),
    ("me", "grace", ("great-aunt", "father's side")),
    ("me", "paula", ("cousin once removed", "father's side")),
    ("me", "cora", ("second cousin", "father's side")),
    ("me", "kit", ("second cousin once removed", "father's side")),
    ("me", "carl", ("second cousin's husband", None)),
    ("me", "hal", ("half-brother", None)),
    ("hal", "mary", ("stepmother", None)),
    ("me", "will", ("stepson", None)),
    ("me", "walt", ("father-in-law", None)),
    ("me", "wilbur", ("wife's grandfather", None)),
    ("me", "gil", ("great-grandson", None)),
    ("me", "nina", ("great-niece", None)),
    ("wren", "sara", ("sister-in-law", None)),
    ("kai", "will", ("brother", None)),          # only Wren is known for Will, so not "half"
    ("gwen", "mary", ("daughter-in-law", None)),
])
def test_relationship_words_for_any_family(made_up, from_id, to_id, expected):
    assert made_up.relation(from_id, to_id) == expected
