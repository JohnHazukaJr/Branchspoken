"""Signing up, signing in and joining a family tree."""

from conftest import eyebrow, form_error, page, sent_invite, sign_in


def test_signed_out_visitors_are_sent_to_sign_in(client):
    response = client.get("/relatives/ruth")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login?next=/relatives/ruth"


def test_public_pages_work_signed_out(client):
    for path in ["/", "/login", "/signup", "/join"]:
        assert client.get(path).status_code == 200, path


def test_sign_in_goes_back_to_the_page_you_wanted(client):
    response = client.post("/login", data={"email": "Daniel@Example.com", "password": "family-stories",
                                           "next": "/relatives/ruth"})
    assert response.headers["Location"] == "/relatives/ruth"


def test_sign_in_never_sends_you_to_another_site(client):
    response = client.post("/login", data={"email": "daniel@example.com", "password": "family-stories",
                                           "next": "https://evil.example.com"})
    assert response.headers["Location"] == "/tree"


def test_wrong_password_keeps_the_email(client):
    response = sign_in(client, "daniel@example.com", "wrong-password")
    assert "don't match" in form_error(response)
    assert 'value="daniel@example.com"' in page(response)


def test_sign_out(daniel):
    daniel.post("/logout")
    assert daniel.get("/tree").status_code == 302


def test_sign_up_plants_a_new_tree(stranger):
    tree = page(stranger.get("/tree"))
    assert "1 person" in tree
    assert "The Lund Family" in tree
    assert eyebrow(stranger, "rosa") == "This is you"


def test_sign_up_problems(client):
    short = client.post("/signup", data={"first_name": "A", "last_name": "B", "email": "a@example.com",
                                         "password": "short", "tree_name": "Tree"})
    assert "at least 8 characters" in form_error(short)

    taken = client.post("/signup", data={"first_name": "A", "last_name": "B", "email": "DANIEL@example.com",
                                         "password": "long-enough-1", "tree_name": "Tree"})
    assert "already an account" in form_error(taken)


def test_joining_takes_over_a_pending_invite(client, daniel, thomas):
    _, token, link = sent_invite(daniel.get("/family?invited=claire"))
    # the link fills in the name the family used
    assert 'value="Claire"' in page(client.get(link))
    client.post("/join", data={"code": "MILLER-K7QF-29XD", "invite": token, "first_name": "Claire",
                               "last_name": "Miller", "email": "claire@example.com", "password": "long-enough-1"})
    # Claire was already on the tree as Daniel's sister, now she's signed in as her
    assert eyebrow(client, "daniel") == "Your brother"
    members = page(thomas.get("/family"))
    assert "Claire Miller" in members
    assert "Pending" not in members.split("Claire Miller")[1].split("</li>")[0]


def test_the_tree_code_and_a_name_cant_take_someones_invite(client, thomas):
    # anyone with the family-wide code who types Claire's name joins as someone new
    client.post("/join", data={"code": "MILLER-K7QF-29XD", "first_name": "Claire", "last_name": "Miller",
                               "email": "notclaire@example.com", "password": "long-enough-1"})
    assert eyebrow(client, "daniel") == "Your relative"
    claire = page(thomas.get("/family")).split("Claire Miller")[1].split("</li>")[0]
    assert "Pending" in claire or "invited" in claire


def test_a_made_up_invite_link_saves_no_spot(client):
    html = page(client.get("/join?code=MILLER-K7QF-29XD&invite=guess"))
    assert "saved a spot" not in html


def test_joining_with_a_wrong_code(client):
    response = client.get("/join?code=MILLER-0000")
    assert "couldn't find that invite code" in form_error(response)
