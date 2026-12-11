import os
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import (Flask, abort, g, redirect, render_template, request,
                   send_file, send_from_directory, session, url_for)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
from markupsafe import Markup, escape

import accounts
import mail
import archive as shoebox
import db
import events as timeline_events
import export
import family as fam
import invites
import memories
import places as mapbook
import relatives
import storage

REQUIRED_SETTINGS = ["SECRET_KEY", "DATABASE_URL"]
missing = [name for name in REQUIRED_SETTINGS if not os.environ.get(name)]
if missing:
    raise RuntimeError(
        f"Missing setting(s): {', '.join(missing)}. Locally, copy .env.example to .env. "
        "On a host like Render, add them as environment variables.")

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SESSION_COOKIE_HTTPONLY=True,                    # scripts can't read the login cookie
    SESSION_COOKIE_SAMESITE="Lax",
    # only send the login cookie over HTTPS once the site is online
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes"),
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),   # "Keep me signed in"
    MAX_CONTENT_LENGTH=25 * 1024 * 1024,             # biggest upload: 25 MB
)
db.init_app(app)

# online, recordings and photos saved inside the app's own folder are lost on the next deploy
if app.config["SESSION_COOKIE_SECURE"] and not os.environ.get("UPLOAD_DIR") and not storage.in_bucket():
    app.logger.warning("Neither UPLOAD_DIR nor STORAGE_BUCKET is set, so uploads are saved in %s and won't "
                       "survive a redeploy. Point UPLOAD_DIR at a persistent disk, or use a bucket.",
                       storage.UPLOAD_DIR)

# behind a host like Render, trust its proxy for the visitor's address and https,
# so rate limits count each visitor separately and emailed links start with https://
if os.environ.get("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes"):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# every form that changes something has to carry a token from our own pages
csrf = CSRFProtect(app)

# slow down anyone guessing passwords or invite codes
limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")


# ---------- Security headers ----------

# recordings and photos kept in a bucket are loaded straight from it
_bucket = ""
if storage.in_bucket():
    _parts = urlsplit(storage.ENDPOINT)
    _bucket = f" {_parts.scheme}://{_parts.netloc}"

CONTENT_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' https://fonts.googleapis.com 'unsafe-inline'",   # map pins set their spot inline
    "font-src https://fonts.gstatic.com",
    # blob: shows a picked photo before it's saved; the map's tiles come from OpenStreetMap
    "img-src 'self' data: blob: https://tile.openstreetmap.org" + _bucket,
    "media-src 'self' blob:" + _bucket,
    "connect-src 'self' https://nominatim.openstreetmap.org",   # "Find a town" on the map
    "form-action 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "object-src 'none'",
])


@app.after_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = CONTENT_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
    if request.is_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if g.get("viewer"):
        # family pages shouldn't be kept in shared caches
        response.headers["Cache-Control"] = "private, no-store"
    return response


# ---------- Error pages ----------

@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", title="Not found",
                           message="We couldn't find that page, or it belongs to a family you're not part of."), 404


@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", title="Not allowed",
                           message="Only the tree's Keeper and Editors can change this."), 403


@app.errorhandler(429)
def too_many_tries(error):
    return render_template("error.html", title="Too many tries",
                           message="Please wait a few minutes before trying again."), 429


@app.errorhandler(CSRFError)
def form_expired(error):
    return render_template("error.html", title="That form expired",
                           message="Go back, refresh the page and try again."), 400


@app.errorhandler(413)
def too_big(error):
    return render_template("error.html", title="That file is too big",
                           message="Files can be up to 25 MB."), 413


@app.errorhandler(500)
def server_error(error):
    # Flask has already logged the details for whoever runs the site
    return render_template("error.html", title="Something went wrong",
                           message="That didn't work on our end. Nothing you did caused it. "
                                   "Try again in a moment."), 500


# pages you can see without signing in
PUBLIC_PAGES = {"welcome", "login", "signup", "join", "forgot_password", "reset_password", "static"}


# ---------- Signing in ----------

def sign_in(user_id, person_id, family_id, remember=False):
    session.clear()
    session.permanent = remember
    session["user_id"] = user_id
    session["person_id"] = person_id
    session["family_id"] = family_id
    session["key"] = accounts.session_key(accounts.get_user(user_id))


def safe_next(target):
    """Only send people back to a page on this site after signing in."""
    if target:
        # browsers read a backslash as a slash, so /\\evil.example would leave the site
        cleaned = target.replace("\\", "/")
        parts = urlsplit(cleaned)
        if (cleaned.startswith("/") and not cleaned.startswith("//") and not parts.scheme and not parts.netloc
                and not any(ord(c) < 32 for c in cleaned)):
            return cleaned
    return url_for("tree")


@app.before_request
def load_viewer():
    if request.endpoint == "static":
        return None

    # signed out if the account was deleted, or its password changed on another device
    if "user_id" in session:
        user = accounts.get_user(session["user_id"])
        if (not user or user["person_id"] != session.get("person_id")
                or session.get("key") != accounts.session_key(user)):
            session.clear()

    fam.refresh(session.get("person_id"))

    # the database was reset or the person was removed
    if session.get("person_id") and session["person_id"] not in fam.state().people:
        session.clear()
        fam.refresh(None)

    g.viewer = fam.get_person(session["person_id"]) if "person_id" in session else None
    g.families = accounts.families_of(session["person_id"]) if g.viewer else []

    if g.viewer is None and request.endpoint not in PUBLIC_PAGES:
        return redirect(url_for("login", next=request.full_path.rstrip("?")))
    return None


def current_family():
    """The tree being looked at, as long as the viewer belongs to it."""
    family_id = session.get("family_id")
    if family_id not in g.families:
        family_id = g.families[0] if g.families else None
        session["family_id"] = family_id
    return family_id


def can_tend_here():
    """Keepers and Editors of the tree being looked at."""
    family_id = current_family()
    return bool(family_id) and fam.can_tend(family_id)


def story_people(family_id):
    """Who a story shared in this tree can be about: the tree's own people, never another tree's."""
    ids = fam.tree_and_members(family_id) if family_id else set()
    people = [fam.get_person(pid) for pid in ids if fam.can_see(pid)]
    return sorted(people, key=lambda p: (p["born"] is None, p["born"] or 0, p["id"]))


def chosen_people(values, family_id):
    """The people ticked on a story form, keeping only those in the story's tree."""
    allowed = fam.tree_and_members(family_id) if family_id else set()
    return [pid for pid in dict.fromkeys(values.getlist("about")) if pid in allowed and fam.can_see(pid)]


def new_story_family(values, reply_to=None):
    """The tree a new story goes in: the one the story it answers is in,
    otherwise where the people it's about are drawn."""
    if reply_to:
        return fam.state().stories[reply_to]["family"]
    return story_family([pid for pid in values.getlist("about") if fam.can_see(pid)])


def record_in(record_id, family_id):
    """A shoebox record, as long as it's in the story's tree."""
    if record_id and fam.can_see_record(record_id) and fam.state().records[record_id]["family"] == family_id:
        return record_id
    return None


def story_family(subjects):
    """The tree a new story is shared in: the one being looked at, unless nobody
    it's about is drawn there, then the viewer's first tree where they are."""
    here = current_family()
    for family_id in [here] + [f for f in g.families if f != here]:
        if family_id and set(subjects) & fam.tree_and_members(family_id):
            return family_id
    return here


app.jinja_env.globals["this_year"] = lambda: date.today().year
app.jinja_env.globals["can_tend_here"] = can_tend_here
app.jinja_env.filters["side_class"] = fam.side_class


@app.template_filter("count")
def count_of(n, word, plural=None):
    """'1 story', '3 stories', '1 person', '4 people'."""
    n = n if isinstance(n, int) else len(n)
    return f"{n} {word if n == 1 else plural or word + 's'}"


@app.template_filter("media_url")
def media_url(path):
    """Family uploads go through /media so they stay private, the rest is static."""
    if path.startswith("uploads/"):
        return url_for("media", filename=path.removeprefix("uploads/"))
    return url_for("static", filename=path)


@app.template_filter("media_exists")
def media_exists(path):
    """False if a recording or photo's file has gone missing, so pages can say so."""
    if not path:
        return False
    if path.startswith("uploads/"):
        return storage.exists(path.removeprefix("uploads/"))
    return (Path(app.static_folder) / path).is_file()


@app.template_filter("record_links")
def record_links(text):
    """Turn [words](record-id) in a transcript into a highlighted link to the record."""
    def link(match):
        return f'<a href="{url_for("record", record_id=match.group(2))}"><mark>{match.group(1)}</mark></a>'
    return Markup(re.sub(r"\[([^\]]+)\]\(([\w-]+)\)", link, str(escape(text))))


# ---------- Welcome and accounts ----------

@app.route("/")
def welcome():
    if g.viewer:
        return redirect(url_for("tree"))
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute; 50 per hour", methods=["POST"])
def login():
    if g.viewer:
        return redirect(url_for("tree"))

    error = None
    if request.method == "POST":
        user = accounts.check_login(request.form.get("email", ""), request.form.get("password", ""))
        if user:
            families = accounts.families_of(user["person_id"])
            sign_in(user["id"], user["person_id"], families[0] if families else None,
                    remember="remember" in request.form)
            return redirect(safe_next(request.form.get("next")))
        error = "That email and password don't match. Try again."

    return render_template("login.html", error=error, form=request.form,
                           next=request.values.get("next", ""))


@app.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot_password():
    """Email a link to choose a new password. The page says the same thing whether
    or not there's an account, so it can't be used to find out who has one."""
    sent = False
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        reset = accounts.start_password_reset(email) if email else None
        if reset:
            token, first = reset
            link = url_for("reset_password", token=token, _external=True)
            try:
                mail.send(email, "Choose a new Branch Spoken password",
                          f"Hi {first},\n\nSomeone asked to reset the password for your Branch Spoken account. "
                          f"To choose a new one, open this link within the next hour:\n\n{link}\n\n"
                          "If that wasn't you, you can ignore this email. Your password hasn't changed.")
            except Exception:
                app.logger.exception("Couldn't send the password reset email")
        sent = True
    return render_template("forgot-password.html", sent=sent, form=request.form)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset_password(token):
    if not accounts.user_for_reset(token):
        return render_template("error.html", title="That link has expired",
                               message="Reset links work once, for an hour. Ask for a new one from the sign-in page."), 404

    error = None
    if request.method == "POST":
        try:
            user = accounts.reset_password(token, request.form.get("password", ""))
        except accounts.AccountError as problem:
            error = str(problem)
        else:
            families = accounts.families_of(user["person_id"])
            sign_in(user["id"], user["person_id"], families[0] if families else None)
            return redirect(url_for("tree"))
    return render_template("reset-password.html", token=token, error=error)


@app.route("/signup", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def signup():
    if g.viewer:
        return redirect(url_for("tree"))

    error = None
    if request.method == "POST":
        form = request.form
        born = int(form["birth_year"]) if form.get("birth_year", "").strip().isdigit() else None
        try:
            user_id, person_id, family_id = accounts.sign_up(
                form.get("first_name", ""), form.get("last_name", ""), born,
                form.get("email", ""), form.get("password", ""), form.get("tree_name", ""), sex=form.get("sex"))
        except accounts.AccountError as problem:
            error = str(problem)
        else:
            sign_in(user_id, person_id, family_id)
            return redirect(url_for("tree"))

    return render_template("signup.html", error=error, form=request.form)


@app.route("/join", methods=["GET", "POST"])
@limiter.limit("20 per hour", exempt_when=lambda: not request.values.get("code"))
def join():
    error = None
    code = request.values.get("code", "").strip()
    # from a personal invite link: the spot saved for whoever it was sent to
    token = request.values.get("invite", "").strip()[:64]

    if request.method == "POST" and g.viewer:
        # already has an account: join this tree too
        try:
            family_id = accounts.join_with_account(g.viewer["id"], code, invite_token=token)
        except accounts.AccountError as problem:
            error = str(problem)
        else:
            session["family_id"] = family_id
            return redirect(url_for("tree"))
    elif request.method == "POST":
        form = request.form
        try:
            user_id, person_id, family_id = accounts.join(
                code, form.get("first_name", ""), form.get("last_name", ""), form.get("email", ""),
                form.get("password", ""), sex=form.get("sex"), invite_token=token)
        except accounts.AccountError as problem:
            error = str(problem)
        else:
            sign_in(user_id, person_id, family_id)
            return redirect(url_for("tree"))

    invite = spot = None
    if code:
        found = accounts.find_family_by_code(code)
        if found:
            invite = fam.invite(found["id"])
            spot = accounts.find_invite(found["id"], token)
        elif request.method == "GET":
            error = "We couldn't find that invite code. Check it and try again."

    # the names the family used, until they type their own
    form = request.form if request.method == "POST" or not spot else {
        "first_name": spot["first_name"], "last_name": spot["last_name"]}
    return render_template("join.html", invite=invite, code=code, error=error, form=form,
                           spot=spot, token=token if spot else "")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("welcome"))


# ---------- The family ----------

@app.route("/tree")
def tree():
    family_id = request.args.get("family")
    if family_id:
        if family_id not in g.families:
            abort(404)
        session["family_id"] = family_id
    else:
        family_id = current_family()

    if not family_id:
        abort(404)
    family_tree = fam.family_tree(family_id)
    families = {fid: fam.state().families[fid] for fid in g.families}
    # members who joined but aren't drawn yet: Keepers and Editors can place them
    can_place = fam.state().viewer_roles.get(family_id) in ("keeper", "editor")
    invited = {m["person"] for m in fam.state().members if m["family"] == family_id and m["role"] == "pending"}
    waiting = [p for p in fam.unplaced_members(family_id) if p["id"] not in invited]
    return render_template("tree.html", tree=family_tree, families=families,
                           waiting=waiting if can_place else [],
                           viewer_placed=g.viewer["id"] in fam.tree_people(family_id))


@app.route("/relatives/<person_id>")
def relative(person_id):
    if not fam.can_see(person_id):
        abort(404)
    profile = fam.profile(person_id)
    return render_template("relative.html", **profile)


@app.route("/relatives/<person_id>/listen")
def listen(person_id):
    """Every voice story about someone, oldest first, played one after another."""
    if not fam.can_see(person_id):
        abort(404)
    voice = [s for s in fam.stories_about(person_id) if s["type"] == "voice"]
    if not voice:
        return redirect(url_for("relative", person_id=person_id))
    voice.sort(key=lambda s: s.get("year") or 9999)
    return render_template("listen.html", person=fam.get_person(person_id), stories=voice,
                           minutes=sum(s.get("minutes") or 0 for s in voice))


@app.route("/relatives/<person_id>/add", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def add_relative(person_id):
    if not fam.can_see(person_id):
        abort(404)
    if not fam.can_add_relatives(person_id):
        abort(403)

    anchor = fam.get_person(person_id)
    family_id = next(f for f in fam.families_with(person_id)
                     if fam.state().viewer_roles.get(f) in ("keeper", "editor"))
    existing = fam.unplaced_members(family_id, exclude=[person_id])
    values = request.form if request.method == "POST" else request.args
    relation = values.get("as", "parent")
    error = None

    if request.method == "POST":
        existing_id = request.form.get("existing") or None
        if existing_id and existing_id not in [p["id"] for p in existing]:
            existing_id = None
        try:
            new_id = relatives.add_relative(
                person_id, relation, request.form, request.files, family_id,
                existing_id=existing_id, also_spouse="also_spouse" in request.form)
        except relatives.RelativeError as problem:
            error = str(problem)
        else:
            return redirect(url_for("relative", person_id=new_id))

    spouse = fam.get_person(fam.spouse_of(person_id)) if fam.spouse_of(person_id) else None
    return render_template("relative-form.html", mode="add", anchor=anchor, relation=relation,
                           relations=relatives.RELATIONS, existing=existing, spouse=spouse,
                           person={}, error=error, form=request.form)


@app.route("/relatives/<person_id>/edit", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def edit_relative(person_id):
    if not fam.can_see(person_id):
        abort(404)
    if not fam.can_edit_person(person_id):
        abort(403)

    error = None
    if request.method == "POST":
        try:
            relatives.update_person(person_id, request.form, request.files)
        except relatives.RelativeError as problem:
            error = str(problem)
        else:
            return redirect(url_for("relative", person_id=person_id))

    return render_template("relative-form.html", mode="edit", anchor=None,
                           person=fam.get_person(person_id), error=error, form=request.form,
                           can_remove=fam.can_add_relatives(person_id) and person_id != fam.state().viewer_id)


@app.route("/relatives/<person_id>/remove", methods=["GET", "POST"])
def remove_relative(person_id):
    """GET asks "Remove from the tree?", POST removes them."""
    if not fam.can_see(person_id):
        abort(404)
    if not fam.can_add_relatives(person_id) or person_id == fam.state().viewer_id:
        abort(403)

    error = None
    if request.method == "POST":
        try:
            relatives.remove_person(person_id)
        except relatives.RelativeError as problem:
            error = str(problem)
        else:
            return redirect(url_for("tree"))

    plan = relatives.removal_check(person_id)
    return render_template("remove-relative.html", person=fam.get_person(person_id),
                           problem=error or plan["problem"], stories=plan["stories"],
                           invited=plan["invited"])


@app.route("/family", methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])
def family():
    family_id = current_family()
    error = None

    if not family_id:
        abort(404)
    join_url = url_for("join", _external=True)

    if request.method == "POST":
        try:
            person_id = invites.create_invite(
                family_id, g.viewer["id"], request.form.get("name", ""),
                request.form.get("relationship", ""), request.form.get("contact", ""),
                on_tree=fam.tree_people(family_id))
        except invites.InviteError as problem:
            error = str(problem)
        else:
            # with email set up, an emailed invite goes out straight away
            ready = invites.get_invite(family_id, person_id, g.viewer["id"], join_url)
            emailed = False
            if ready["email"] and mail.configured():
                try:
                    mail.send(ready["email"], f"Join {ready['family_name']} on Branch Spoken", ready["message"])
                    emailed = True
                except Exception:
                    app.logger.exception("Couldn't send the invite email")
            # show the invite ready to send
            return redirect(url_for("family", invited=person_id, emailed=int(emailed)) + "#invite-ready")

    # the invite just sent, only for the person who sent it
    sent = invites.get_invite(family_id, request.args.get("invited", ""), g.viewer["id"], join_url)
    is_keeper = accounts.role_in(g.viewer["id"], family_id) == "keeper"

    return render_template("family.html", members=fam.members(family_id),
                           invite_code=fam.state().families[family_id]["invite_code"], join_url=join_url,
                           family_name=fam.state().families[family_id]["name"],
                           is_keeper=is_keeper, emailed=request.args.get("emailed") == "1",
                           questions=fam.family_questions(family_id) if is_keeper else [],
                           message=request.args.get("saved"),
                           relationships=invites.RELATIONSHIPS, sent=sent, error=error,
                           # "Invite" on someone's page fills in their name and relationship
                           form=request.form if request.method == "POST" else request.args)


SAVED_MESSAGES = {"name": "The tree's new name is saved.", "questions": "The interview questions are saved."}


@app.route("/family/rename", methods=["POST"])
def rename_family():
    family_id = current_family()
    if accounts.role_in(g.viewer["id"], family_id) != "keeper":
        abort(403)
    try:
        accounts.rename_family(family_id, request.form.get("name", ""))
    except accounts.AccountError:
        return redirect(url_for("family") + "#tree-settings")
    return redirect(url_for("family", saved="name") + "#tree-settings")


@app.route("/family/questions", methods=["POST"])
def family_questions():
    """The Keeper's own list of interview questions for the recorder, or back to the starting list."""
    family_id = current_family()
    if accounts.role_in(g.viewer["id"], family_id) != "keeper":
        abort(403)
    text = "" if "reset" in request.form else request.form.get("questions", "")
    accounts.save_questions(family_id, text)
    return redirect(url_for("family", saved="questions") + "#tree-settings")


@app.route("/family/invites/<person_id>/cancel", methods=["POST"])
def cancel_invite(person_id):
    family_id = current_family()
    is_keeper = accounts.role_in(g.viewer["id"], family_id) == "keeper"
    if not invites.cancel_invite(family_id, person_id, g.viewer["id"], is_keeper):
        abort(404)
    return redirect(url_for("family"))


@app.route("/family/members/<person_id>/role", methods=["POST"])
def change_role(person_id):
    """Keepers can make members Editors or Storytellers."""
    family_id = current_family()
    if accounts.role_in(g.viewer["id"], family_id) != "keeper" or person_id == g.viewer["id"]:
        abort(403)
    if not accounts.change_role(family_id, person_id, request.form.get("role", "")):
        abort(404)
    return redirect(url_for("family") + "#members-heading")


@app.route("/account", methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])
def account():
    """Email, password, leaving or handing over a tree, and deleting the account."""
    user_id, me = session["user_id"], g.viewer["id"]
    error = message = None
    action = request.form.get("action")

    try:
        if action == "email":
            accounts.change_email(user_id, request.form.get("password", ""), request.form.get("email", ""))
            message = "Your email is updated."
        elif action == "password":
            user = accounts.change_password(user_id, request.form.get("current", ""), request.form.get("new", ""))
            session["key"] = accounts.session_key(user)   # stay signed in here, other devices are signed out
            message = "Your password is changed. Any other devices you were signed in on have been signed out."
        elif action == "leave":
            family_id = request.form.get("family", "")
            name = fam.state().families.get(family_id, {}).get("name", "that tree")
            accounts.leave_family(me, family_id)
            if session.get("family_id") == family_id:
                session.pop("family_id")
            message = f"You've left {name}."
        elif action == "hand_over":
            family_id = request.form.get("family", "")
            accounts.hand_over(family_id, me, request.form.get("to", ""))
            message = f"{fam.state().families[family_id]['name']} has a new Keeper. You're an Editor there now."
        elif action == "delete":
            if "confirm" not in request.form:
                raise accounts.AccountError("Tick the box to confirm you want to delete everything listed.")
            mine = accounts.my_families(me)
            blocked = [f["name"] for f in mine if f["role"] == "keeper" and f["others"]]
            if blocked:
                raise accounts.AccountError(f"Hand {', '.join(blocked)} over to someone first, so it stays with your family.")
            going = [f["family_id"] for f in mine if f["role"] == "keeper"]
            accounts.delete_account(user_id, request.form.get("password", ""), going,
                                    fam.people_only_in(going, leaving=me))
            session.clear()
            return render_template("error.html", title="Your account is deleted",
                                   message="Everything that was only yours is gone. Thank you for the stories.")
    except accounts.AccountError as problem:
        error = str(problem)

    user = accounts.get_user(user_id)
    mine = accounts.my_families(me)
    for f in mine:
        f["candidates"] = accounts.keeper_candidates(f["family_id"], me) if f["role"] == "keeper" else []
    going = [f for f in mine if f["role"] == "keeper" and not f["others"]]
    return render_template("account.html", user=user, families=mine, going=going,
                           error=error, message=message, action=action)


@app.route("/family/download")
@limiter.limit("10 per hour")
def download_family():
    """The whole tree as a zip, so a family always has its own copy."""
    family_id = current_family()
    if not family_id:
        abort(404)
    name = fam.state().families[family_id]["name"]
    return send_file(export.family_zip(family_id), mimetype="application/zip", as_attachment=True,
                     download_name=f"{export.slug(name)}-{date.today().isoformat()}.zip")


@app.route("/family/new-invite-code", methods=["POST"])
def new_invite_code():
    family_id = current_family()
    if accounts.role_in(g.viewer["id"], family_id) != "keeper":
        abort(403)
    accounts.new_invite_code(family_id)
    return redirect(url_for("family"))


# ---------- Stories ----------

@app.route("/stories")
def stories():
    story_list = fam.all_stories()
    place = fam.state().places.get(request.args.get("place"))
    place = place if place and place["family"] in fam.state().viewer_families else None
    if place:
        story_list = [s for s in story_list if s.get("place") == request.args["place"]]

    # stories that don't match stay on the page, hidden, so filters.js can show them again
    story_type = request.args.get("type", "")
    story_type = story_type if story_type in fam.STORY_TYPES else ""
    search = request.args.get("q", "").strip()[:100]
    for s in story_list:
        s["search"] = fam.search_text(s)
        s["hidden"] = not fam.story_matches(s, story_type, search)
    shown = len([s for s in story_list if not s["hidden"]])

    return render_template("stories.html", stories=story_list, place=place, story_type=story_type,
                           timeline_title=fam.timeline_title(),
                           types=fam.STORY_TYPES, search=search, shown=shown,
                           total=len(fam.all_stories()), teller_count=len(fam.storytellers()))


@app.route("/stories/<story_id>")
def story(story_id):
    if not fam.can_see_story(story_id):
        abort(404)
    current = fam.get_story(story_id)

    # step through the other stories about the same person
    siblings = fam.stories_about(current["main"]["id"])
    position = next(i for i, s in enumerate(siblings) if s["id"] == story_id)
    previous_story = siblings[position - 1] if len(siblings) > 1 else None
    next_story = siblings[(position + 1) % len(siblings)] if len(siblings) > 1 else None

    return render_template("story.html", story=current, position=position + 1,
                           count=len(siblings), previous_story=previous_story,
                           next_story=next_story, can_edit=fam.can_edit_story(story_id),
                           versions=fam.other_versions(story_id))


@app.route("/stories/<story_id>/edit", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def edit_story(story_id):
    if not fam.can_see_story(story_id):
        abort(404)
    if not fam.can_edit_story(story_id):
        abort(403)

    current = fam.get_story(story_id)
    error = None
    if request.method == "POST":
        form = request.form.to_dict()
        form["transcript"] = request.form.get("story", "")
        subjects = chosen_people(request.form, current["family"])
        try:
            memories.update_story(story_id, form, request.files, subjects, current["family"])
        except memories.StoryError as problem:
            error = str(problem)
        else:
            return redirect(url_for("story", story_id=story_id))
        form_values, about = request.form, subjects
    else:
        # fill the form in with the story as it is now
        place = fam.state().places.get(current.get("place"))
        form_values = {"title": current["title"], "story": "\n\n".join(current["body"]),
                       "when": current.get("era") or "", "place": place["name"] if place else ""}
        about = [p["id"] for p in current["subjects"]]

    people = story_people(current["family"])
    return render_template("write.html", editing=current, people=people, about=about,
                           from_record=None, error=error, form=form_values,
                           records=fam.archive_items(current["family"]))


@app.route("/stories/<story_id>/delete", methods=["GET", "POST"])
def delete_story(story_id):
    """GET asks "Delete this story?", POST deletes it."""
    if not fam.can_see_story(story_id):
        abort(404)
    if not fam.can_edit_story(story_id):
        abort(403)

    current = fam.get_story(story_id)
    if request.method == "POST":
        memories.delete_story(story_id)
        return redirect(url_for("relative", person_id=current["main"]["id"]))
    return render_template("delete-story.html", story=current)


@app.route("/add-memory", methods=["GET", "POST"])
@limiter.limit("30 per hour", methods=["POST"])
def add_memory():
    options = fam.storyteller_options()
    option_ids = [o["person"]["id"] for o in options]
    values = request.form if request.method == "POST" else request.args
    error = kept_audio = None

    if request.method == "POST":
        # only people and records from the tree the story is shared in, whatever the form says
        reply_to = request.form.get("reply")
        reply_to = reply_to if fam.can_see_story(reply_to) else None
        family_id = new_story_family(request.form, reply_to)
        subjects = chosen_people(request.form, family_id)
        teller = request.form.get("storyteller")
        teller_id = teller if teller in option_ids and teller in fam.tree_and_members(family_id) else g.viewer["id"]
        record_id = record_in(request.form.get("record"), family_id)
        # keep the recording now, so a problem with the rest of the form doesn't lose it
        form = request.form.to_dict()
        kept = form.get("kept_audio") if form.get("kept_audio") in session.get("kept_uploads", []) else None
        if request.files.get("audio") and request.files["audio"].filename:
            kept = memories.keep_upload(request.files["audio"], "audio") or kept
            if kept:
                session["kept_uploads"] = (session.get("kept_uploads", []) + [kept])[-5:]
        form["kept_audio"] = kept or ""
        files = {name: f for name, f in request.files.items() if name != "audio" or not kept}
        try:
            story_id = memories.save_memory(form, files, teller_id, subjects, family_id,
                                            record_id=record_id, reply_to=reply_to)
        except memories.StoryError as problem:
            error = str(problem)
            kept_audio = memories.kept_upload(kept, "audio")
        else:
            # recordings kept from earlier tries that this story didn't use
            memories.discard_kept(session.pop("kept_uploads", []))
            return redirect(url_for("story", story_id=story_id))

    ask = values.get("ask") or values.get("storyteller")
    if ask not in option_ids and ask != "me":
        ask = None
    chosen = ask or (option_ids[0] if options else "me")
    reply = values.get("reply")
    reply = fam.get_story(reply) if fam.can_see_story(reply) else None
    about = [pid for pid in values.getlist("about") if fam.can_see(pid)]
    if request.method == "GET":
        about = about or [chosen if chosen != "me" else g.viewer["id"]]
    family_id = reply["family"] if reply else story_family(about)
    about = [pid for pid in about if pid in fam.tree_and_members(family_id)]
    people = story_people(family_id)
    from_record = record_in(values.get("record"), family_id)
    from_record = fam.state().records[from_record] | {"id": from_record} if from_record else None
    return render_template("add-memory.html", options=options, chosen=chosen,
                           about=about, people=people, questions=fam.questions(current_family()),
                           error=error, form=request.form, from_record=from_record, reply=reply,
                           kept_audio=kept_audio if request.method == "POST" else None)


@app.route("/write", methods=["GET", "POST"])
@limiter.limit("30 per hour", methods=["POST"])
def write():
    """Write a story instead of recording it. The writer is always the signed-in person."""
    values = request.form if request.method == "POST" else request.args
    family_id = new_story_family(values)
    record_id = record_in(values.get("record"), family_id)
    error = None

    if request.method == "POST":
        subjects = chosen_people(request.form, family_id)
        form = request.form.to_dict()
        form["transcript"] = request.form.get("story", "")
        try:
            story_id = memories.save_memory(form, request.files, g.viewer["id"], subjects, family_id,
                                            record_id=record_id)
        except memories.StoryError as problem:
            error = str(problem)
        else:
            return redirect(url_for("story", story_id=story_id))

    about = chosen_people(values, family_id)
    from_record = fam.state().records[record_id] | {"id": record_id} if record_id else None
    return render_template("write.html", people=story_people(family_id), about=about, from_record=from_record,
                           error=error, form=request.form, records=fam.archive_items(family_id))


@app.route("/records/<record_id>")
def record(record_id):
    found = fam.get_record(record_id)
    if not found:
        abort(404)
    return render_template("record.html", **found, can_edit=fam.can_tend(found["record"]["family"]))


@app.route("/records/<record_id>/edit", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def edit_record(record_id):
    found = fam.get_record(record_id)
    if not found:
        abort(404)
    if not fam.can_tend(found["record"]["family"]):
        abort(403)
    error = None
    if request.method == "POST":
        try:
            shoebox.update_record(record_id, request.form, request.files)
        except shoebox.RecordError as problem:
            error = str(problem)
        else:
            return redirect(url_for("record", record_id=record_id))
    current = found["record"]
    form = request.form if request.method == "POST" else {
        "title": current["title"], "kind": current["kind"], "year": current.get("year") or "",
        "people": current.get("people") or "", "alt": current.get("alt") or "", "waiting": current.get("waiting") or ""}
    return render_template("scan.html", kinds=shoebox.KINDS, error=error, form=form, editing=current,
                           family_name=fam.state().families[current["family"]]["name"])


@app.route("/records/<record_id>/delete", methods=["GET", "POST"])
def delete_record(record_id):
    """GET asks "Remove from the shoebox?", POST removes it."""
    found = fam.get_record(record_id)
    if not found:
        abort(404)
    if not fam.can_tend(found["record"]["family"]):
        abort(403)
    if request.method == "POST":
        shoebox.delete_record(record_id)
        return redirect(url_for("archive"))
    return render_template("confirm-delete.html", title=f"Remove {found['record']['title']} from the shoebox?",
                           heading=found["record"]["title"],
                           detail=f"{len(found['stories'])} {'story draws' if len(found['stories']) == 1 else 'stories draw'} "
                                  "on it. They'll keep their words, without the link." if found["stories"] else
                                  "Its picture is deleted too. This can't be undone.",
                           action=url_for("delete_record", record_id=record_id),
                           back=url_for("record", record_id=record_id), button="Remove from the shoebox")


@app.route("/media/<path:filename>")
def media(filename):
    """A recording or photo, only for people who can see the story it belongs to."""
    path = f"uploads/{filename}"
    if not fam.can_see_media(path) and path not in session.get("kept_uploads", []):
        abort(404)
    if storage.in_bucket():
        # the family check is done, so hand over a link to the bucket that stops working in an hour
        return redirect(storage.link(filename))
    return send_from_directory(storage.UPLOAD_DIR, filename)


# ---------- Exploring ----------

@app.route("/timeline")
def timeline():
    entries = fam.timeline()
    # the first marked moment, like "Where the branches meet · 1994", gets a shortcut
    jump = next((e for e in entries if e.get("anchor")), None)
    return render_template("timeline.html", entries=entries, title=fam.timeline_title(),
                           sides=fam.timeline_sides(), jump=jump, can_add=can_tend_here())


def _event_form(family_id, event=None):
    """Add or change a moment on the timeline."""
    sides = [value for value, _ in fam.side_options()]
    stories = {s["id"]: s for s in fam.stories_in(family_id)}
    error = None
    if request.method == "POST":
        try:
            if event:
                timeline_events.update_event(event["id"], request.form, sides, stories)
            else:
                timeline_events.add_event(family_id, request.form, sides, stories)
        except timeline_events.EventError as problem:
            error = str(problem)
        else:
            return redirect(url_for("timeline"))
    form = request.form if request.method == "POST" else (
        {"title": event["title"], "year": event["year"], "side": event["side"],
         "story": event.get("story") or "", "note": event.get("note") or ""} if event else request.args)
    return render_template("event-form.html", event=event, form=form, error=error,
                           sides=fam.side_options(), stories=stories.values())


@app.route("/timeline/add", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def add_event():
    family_id = current_family()
    if not family_id:
        abort(404)
    if not fam.can_tend(family_id):
        abort(403)
    return _event_form(family_id)


@app.route("/timeline/events/<int:event_id>/edit", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def edit_event(event_id):
    event = fam.get_event(event_id)
    if not event:
        abort(404)
    if not fam.can_tend(event["family"]):
        abort(403)
    return _event_form(event["family"], event)


@app.route("/timeline/events/<int:event_id>/delete", methods=["GET", "POST"])
def delete_event(event_id):
    """GET asks "Remove from the timeline?", POST removes it."""
    event = fam.get_event(event_id)
    if not event:
        abort(404)
    if not fam.can_tend(event["family"]):
        abort(403)
    if request.method == "POST":
        timeline_events.delete_event(event_id)
        return redirect(url_for("timeline"))
    return render_template("confirm-delete.html", title=f"Remove {event['title']} from the timeline?",
                           heading=str(event["year"]), detail="Any story it links to stays. This can't be undone.",
                           action=url_for("delete_event", event_id=event_id),
                           back=url_for("edit_event", event_id=event_id), button="Remove from the timeline")


@app.route("/map")
def family_map():
    places = fam.places()
    journeys = fam.journeys()
    # what map.js draws, so the page needs no other requests
    pins = [{"id": p["id"], "name": p["name"], "short": p["short"], "lat": p["lat"], "lng": p["lng"],
             "side": fam.side_class(p["side"]), "stories": p["story_count"],
             "url": url_for("stories", place=p["id"]) if p["story_count"] else None}
            for p in places if p["pinned"]]
    lines = [{"from": [j["start"]["lat"], j["start"]["lng"]], "to": [j["end"]["lat"], j["end"]["lng"]],
              "side": fam.side_class(j["side"]), "year": j["year"], "text": j["text"]}
             for j in journeys if j["miles"] is not None]
    return render_template("map.html", places=places, journeys=journeys, summary=fam.map_summary(),
                           map_data={"pins": pins, "journeys": lines}, can_add=can_tend_here())


def _place_form(family_id, place=None):
    error = None
    sides = [value for value, _ in fam.side_options()]
    if request.method == "POST":
        try:
            if place:
                mapbook.update_place(place["id"], request.form, sides)
                place_id = place["id"]
            else:
                place_id = mapbook.add_place(family_id, request.form, sides)
        except mapbook.PlaceError as problem:
            error = str(problem)
        else:
            return redirect(url_for("family_map") + f"#place-{place_id}")
    form = request.form if request.method == "POST" else (
        {"name": place["name"], "short": place["short"], "families": place.get("families") or "",
         "years": place.get("years") or "", "side": place["side"],
         "lat": "" if place["lat"] is None else place["lat"],
         "lng": "" if place["lng"] is None else place["lng"]} if place else request.args)
    return render_template("place-form.html", place=place, form=form, error=error, sides=fam.side_options())


@app.route("/map/places/add", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def add_place():
    family_id = current_family()
    if not family_id:
        abort(404)
    if not fam.can_tend(family_id):
        abort(403)
    return _place_form(family_id)


@app.route("/map/places/<place_id>/edit", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def edit_place(place_id):
    place = fam.get_place(place_id)
    if not place:
        abort(404)
    if not fam.can_tend(place["family"]):
        abort(403)
    return _place_form(place["family"], place)


@app.route("/map/places/<place_id>/delete", methods=["GET", "POST"])
def delete_place(place_id):
    place = fam.get_place(place_id)
    if not place:
        abort(404)
    if not fam.can_tend(place["family"]):
        abort(403)
    if request.method == "POST":
        mapbook.delete_place(place_id)
        return redirect(url_for("family_map"))
    trips = [j for j in fam.journeys() if place_id in (j["from"], j["to"])]
    count = len([s for s in fam.all_stories() if s.get("place") == place_id])
    detail = []
    if trips:
        detail.append(f"{len(trips)} {'journey' if len(trips) == 1 else 'journeys'} to or from it will be removed too.")
    if count:
        detail.append(f"{count} {'story keeps' if count == 1 else 'stories keep'} their words, without the pin.")
    return render_template("confirm-delete.html", title=f"Remove {place['name']} from the map?",
                           heading=place["name"], detail=" ".join(detail) or "This can't be undone.",
                           action=url_for("delete_place", place_id=place_id),
                           back=url_for("edit_place", place_id=place_id), button="Remove from the map")


def _journey_form(family_id, journey=None):
    error = None
    places = {p["id"]: p for p in fam.places() if p["family"] == family_id}
    sides = [value for value, _ in fam.side_options()]
    stories = {s["id"]: s for s in fam.stories_in(family_id)}
    if request.method == "POST":
        try:
            if journey:
                mapbook.update_journey(journey["id"], request.form, places, sides, stories)
            else:
                mapbook.add_journey(family_id, request.form, places, sides, stories)
        except mapbook.PlaceError as problem:
            error = str(problem)
        else:
            return redirect(url_for("family_map") + "#journeys-heading")
    form = request.form if request.method == "POST" else (
        {"from": journey["from"], "to": journey["to"], "year": journey["year"], "text": journey["text"],
         "side": journey["side"], "story": journey["story"]["id"] if journey["story"] else ""}
        if journey else request.args)
    return render_template("journey-form.html", journey=journey, form=form, error=error,
                           places=places.values(), sides=fam.side_options(), stories=stories.values())


@app.route("/map/journeys/add", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def add_journey():
    family_id = current_family()
    if not family_id:
        abort(404)
    if not fam.can_tend(family_id):
        abort(403)
    return _journey_form(family_id)


@app.route("/map/journeys/<int:journey_id>/edit", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def edit_journey(journey_id):
    journey = fam.get_journey(journey_id)
    if not journey:
        abort(404)
    if not journey["can_edit"]:
        abort(403)
    return _journey_form(journey["family"], journey)


@app.route("/map/journeys/<int:journey_id>/delete", methods=["GET", "POST"])
def delete_journey(journey_id):
    """GET asks "Remove this journey?", POST removes it."""
    journey = fam.get_journey(journey_id)
    if not journey:
        abort(404)
    if not journey["can_edit"]:
        abort(403)
    if request.method == "POST":
        mapbook.delete_journey(journey_id)
        return redirect(url_for("family_map") + "#journeys-heading")
    return render_template("confirm-delete.html", title="Remove this journey from the map?",
                           heading=f"{journey['start']['short']} to {journey['end']['short']}, {journey['year']}",
                           detail="Both places stay on the map, and any story it links to stays too.",
                           action=url_for("delete_journey", journey_id=journey_id),
                           back=url_for("edit_journey", journey_id=journey_id), button="Remove the journey")


@app.route("/archive")
def archive():
    items = fam.archive_items()
    # like the stories page: other kinds stay on the page, hidden, so filters.js can show them again
    kind = request.args.get("type", "")
    kind = kind if kind in shoebox.KINDS else ""
    for item in items:
        item["hidden"] = bool(kind) and item["kind"] != kind
    return render_template("archive.html", items=items, kind=kind,
                           counts=fam.archive_counts(), waiting=fam.waiting_record())


@app.route("/archive/scan", methods=["GET", "POST"])
@limiter.limit("60 per hour", methods=["POST"])
def scan():
    """Add a photo, record or letter to the shoebox."""
    family_id = current_family()
    if not family_id:
        abort(404)
    error = None
    if request.method == "POST":
        try:
            record_id = shoebox.add_record(family_id, request.form, request.files)
        except shoebox.RecordError as problem:
            error = str(problem)
        else:
            return redirect(url_for("record", record_id=record_id))
    return render_template("scan.html", kinds=shoebox.KINDS, error=error, form=request.form,
                           family_name=fam.state().families[family_id]["name"])


if __name__ == "__main__":
    app.run(debug=True)
