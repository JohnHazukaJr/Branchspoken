"""Account settings, and a real site that starts with no families at all."""

import psycopg

import seed
from conftest import PASSWORD, TEST_DATABASE_URL, form_error, page, sign_in


def signed_in(client):
    return client.get("/tree").status_code == 200


# ---------- Email and password ----------

def test_changing_email(daniel, app):
    response = daniel.post("/account", data={"action": "email", "email": "Dan@Example.com", "password": PASSWORD})
    assert "Your email is updated." in page(response)

    fresh = app.test_client()
    sign_in(fresh, "daniel@example.com")
    assert not signed_in(fresh)
    sign_in(fresh, "dan@example.com")
    assert signed_in(fresh)


def test_email_needs_the_password_and_a_free_address(daniel):
    response = daniel.post("/account", data={"action": "email", "email": "dan@example.com", "password": "wrong"})
    assert form_error(response)
    response = daniel.post("/account", data={"action": "email", "email": "thomas@example.com", "password": PASSWORD})
    assert form_error(response) == "There's already an account with that email."


def test_changing_password_signs_out_other_devices(app, daniel):
    phone = app.test_client()
    sign_in(phone, "daniel@example.com")
    assert signed_in(phone)

    response = daniel.post("/account", data={"action": "password", "current": PASSWORD, "new": "a-new-password"})
    assert "Your password is changed." in page(response)
    assert signed_in(daniel)
    assert not signed_in(phone)

    sign_in(phone, "daniel@example.com", "a-new-password")
    assert signed_in(phone)


def test_new_password_must_be_long_enough(daniel):
    response = daniel.post("/account", data={"action": "password", "current": PASSWORD, "new": "short"})
    assert "at least" in form_error(response)
    assert signed_in(daniel)


# ---------- Trees ----------

def test_leaving_one_of_two_trees(daniel):
    assert "Leave " in page(daniel.get("/account"))
    response = daniel.post("/account", data={"action": "leave", "family": "sullivan"})
    assert "You&#39;ve left" in page(response)
    assert "Leave " not in page(response)    # only one tree left

    response = daniel.post("/account", data={"action": "leave", "family": "miller"})
    assert "only tree" in form_error(response)
    assert signed_in(daniel)


def test_keepers_hand_over_before_leaving(thomas, daniel):
    assert 'name="to"' in page(thomas.get("/account"))
    response = thomas.post("/account", data={"action": "hand_over", "family": "miller", "to": "daniel"})
    assert "has a new Keeper" in page(response)

    # Daniel can run the tree now, and Thomas is an Editor
    assert daniel.post("/family/members/emily/role", data={"role": "storyteller"}).status_code == 302
    assert thomas.get("/relatives/ruth/add").status_code == 200
    assert thomas.post("/family/members/emily/role", data={"role": "editor"}).status_code == 403


def test_hand_over_only_to_someone_with_an_account(thomas):
    response = thomas.post("/account", data={"action": "hand_over", "family": "miller", "to": "emily"})
    assert form_error(response) == "Choose someone in the tree who has their own account."


# ---------- Deleting ----------

def test_keeper_with_family_on_the_tree_cant_delete_yet(thomas):
    response = thomas.post("/account", data={"action": "delete", "password": PASSWORD, "confirm": "on"})
    assert "Hand " in form_error(response)
    assert signed_in(thomas)


def test_delete_needs_the_box_ticked_and_the_password(stranger):
    response = stranger.post("/account", data={"action": "delete", "password": "long-enough-1"})
    assert "Tick the box" in form_error(response)
    response = stranger.post("/account", data={"action": "delete", "password": "wrong", "confirm": "on"})
    assert form_error(response)
    assert signed_in(stranger)


def test_deleting_an_account_takes_its_own_tree(app, stranger):
    assert "The Lund Family" in page(stranger.get("/account"))
    response = stranger.post("/account", data={"action": "delete", "password": "long-enough-1", "confirm": "on"})
    assert "Your account is deleted" in page(response)
    assert not signed_in(stranger)

    again = app.test_client()
    sign_in(again, "rosa@example.com", "long-enough-1")
    assert not signed_in(again)
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        assert conn.execute("SELECT count(*) FROM families WHERE name = 'The Lund Family'").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM people WHERE first_name = 'Rosa'").fetchone()[0] == 0
        # the sample family is untouched
        assert conn.execute("SELECT count(*) FROM families").fetchone()[0] == 2


def test_a_storyteller_deleting_stays_on_the_tree(daniel, thomas):
    response = daniel.post("/account", data={"action": "delete", "password": PASSWORD, "confirm": "on"})
    assert "Your account is deleted" in page(response)
    assert not signed_in(daniel)
    # still Thomas's son on the tree, just without an account
    assert thomas.get("/relatives/daniel").status_code == 200


# ---------- A real site, starting empty ----------

def test_a_brand_new_site_works_for_the_first_family(client):
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        seed.create_empty(conn)

    client.post("/signup", data={"first_name": "Nora", "last_name": "Becker", "birth_year": "1988",
                                 "email": "nora@example.com", "password": "long-enough-1",
                                 "tree_name": "The Becker Family", "sex": "female"})
    assert signed_in(client)

    for url in ["/tree", "/stories", "/timeline", "/map", "/archive", "/family", "/account",
                "/write", "/add-memory", "/archive/scan", "/relatives/nora", "/relatives/nora/edit",
                "/relatives/nora/add?as=parent"]:
        assert client.get(url).status_code == 200, url

    # her first relative and first story
    client.post("/relatives/nora/add?as=parent", data={"first_name": "Walter", "last_name": "Becker", "sex": "male"})
    assert "Walter" in page(client.get("/tree"))
    assert client.get("/relatives/walter").status_code == 200


def test_signup_checks_the_birth_year(client):
    response = client.post("/signup", data={"first_name": "Nora", "last_name": "Becker", "birth_year": "3000",
                                            "email": "nora@example.com", "password": "long-enough-1",
                                            "tree_name": "The Becker Family"})
    assert form_error(response) == "Check the year you were born."


def test_setup_refuses_to_wipe_real_accounts(stranger):
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        assert seed.real_accounts(conn) == ["rosa@example.com"]
