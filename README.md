# Branch Spoken

A place for families to keep the stories they tell about each other. Join your family tree, click on a relative, and read the memories other family members have shared about them.

## Features

- **Family tree**: see everyone in your family and open any relative's page. Each family line is drawn from its oldest person down, and where two lines meet through a marriage, that couple and their children get their own section. Relatives can be added in any order: grandparents on both sides, in-laws, and the next generation all find their place. Keepers and Editors add relatives, fix their details, and remove people added by mistake.
- **Relative profiles**: every story about a person in one place, and "Listen to her life", which plays every recording about them, oldest first.
- **Add a memory**: record an interview with guided questions, or write a story, and tag everyone it's about. A story about fixing a lawn mower with Grandpa shows up on both Dad's and Grandpa's pages and stays credited to whoever told it.
- **Remember it differently?**: add your own version of a story, and the versions link to each other.
- **Stories**: search by name, place or year, and filter by voice, photo, record or written.
- **Timeline and map**: both sides of the family on one century, and where everyone comes from. A new place typed into a story joins the family's places.
- **The shoebox**: scan or upload old photos, records and letters, and draft stories from them.
- **Family**: invite relatives with a link or code, and Keepers choose who are Editors and Storytellers. Inviting someone who's already on the tree saves their spot for them, and anyone who joins without one is listed for a Keeper to place.
- **Your stories stay yours**: anyone in a tree can download all of it as a zip: every story as a text file, the original recordings, photos and scans, spreadsheets of people and records, and a `family.json` for moving to another program. No subscription is needed to keep access.
- **Finding your way**: the Branch Spoken name at the top of every page leads home, and the account button beside it opens your page, account settings, the download and Sign out.
- **More than one family**: a person can belong to two family trees and switch between them, and each story stays with the family it was shared in. Someone with an account joins another tree from its invite code, and takes the spot that family saved for them.

## Where it runs

Branch Spoken is a website, built phone-first, so it works in any browser on a phone, tablet or computer. On a phone it can be added to the home screen (Share > Add to Home Screen on iPhone, Install app on Android), where it opens full screen like an app. Chrome and Edge can install it on a computer the same way. There's no separate app store version.

## Stack

1. HTML, CSS and JavaScript front end
2. Flask
3. PostgreSQL

## Project structure

```
branchspoken/
├── app.py                # Flask app and page routes
├── db.py                 # PostgreSQL connection, loads the family for each request
├── accounts.py           # Sign up, sign in and joining a tree
├── memories.py           # Saves, edits and deletes stories and checks uploaded recordings and photos
├── invites.py            # Inviting relatives and cancelling invites
├── relatives.py          # Adding, editing and removing relatives on the tree
├── export.py             # Downloading a whole tree as a zip
├── archive.py            # Adding photos, records and letters to the shoebox
├── mail.py               # Sends password reset emails (or prints them while trying it out)
├── requirements-dev.txt  # Adds pytest for running the tests
├── tests/                # Automated tests (pytest)
├── uploads/              # Recordings and photos families add (not in git)
├── data.py               # Sample family that seed.py loads into the database
├── family.py             # Relationships, story counts and page data
├── schema.sql            # PostgreSQL tables
├── upgrade.sql           # Brings an existing database up to date without wiping it
├── seed.py               # Creates the tables, with or without the sample family
├── gunicorn.conf.py      # Settings for running it online
├── .env.example          # Settings to copy into .env
├── requirements.txt
├── static/
│   ├── css/
│   │   └── style.css     # Styles shared by every page
│   └── js/
│       ├── tree.js       # Switch between family trees
│       ├── filters.js    # Filter and search stories and the archive
│       ├── invite.js     # Copy the invite link and change members' roles
│       ├── share.js      # Share a relative's page
│       ├── story.js      # Follow the transcript while a story plays
│       ├── listen.js     # Play someone's recordings one after another
│       ├── write.js      # Check and preview photos, and stop double saves, on forms
│       ├── relative-form.js  # Show only the fields that fit when adding a relative
│       └── recorder.js   # Record, time and transcribe interviews
├── templates/
│   ├── base.html         # Page layout every template extends
│   ├── partials/
│   │   ├── tabbar.html   # Bottom navigation
│   │   └── stories.html  # Story rows and bylines used on several pages
│   ├── index.html        # Welcome page
│   ├── login.html        # Sign in
│   ├── forgot-password.html  # Ask for a password reset link
│   ├── reset-password.html   # Choose a new password from the link
│   ├── signup.html       # Create an account and a new family tree
│   ├── join.html         # Join a family tree from an invite
│   ├── tree.html         # Family tree home page
│   ├── relative.html     # A relative's profile and their stories
│   ├── relative-form.html    # Add a relative or edit someone's details
│   ├── remove-relative.html  # "Remove from the tree?"
│   ├── listen.html       # Every recording about someone, played in order
│   ├── story.html        # Read or listen to a single story
│   ├── write.html        # Write or edit a story
│   ├── delete-story.html # "Delete this story?"
│   ├── add-memory.html   # Record a relative with guided interview questions
│   ├── timeline.html     # Both sides of the family on one timeline
│   ├── map.html          # Where the family comes from
│   ├── family.html       # Invite relatives and see who is in the tree
│   ├── archive.html      # The shoebox: old photos, records and letters
│   ├── scan.html         # Add something to the shoebox
│   ├── record.html       # One item from the shoebox
│   └── stories.html      # Every story, with search and filters
└── README.md
```

## Pages

| URL | Page |
| --- | --- |
| `/` | Welcome |
| `/login` | Sign in |
| `/forgot-password` | Email a link to choose a new password |
| `/reset-password/<token>` | Choose a new password (the emailed link, good for an hour) |
| `/signup` | Plant a new tree |
| `/join` | Join a tree from an invite |
| `/tree` | Family tree |
| `/relatives/<id>` | A relative's profile |
| `/relatives/<id>/listen` | Every recording about them, oldest first |
| `/relatives/<id>/add` | Add a parent, child, spouse or sibling (Keepers and Editors) |
| `/relatives/<id>/edit` | Edit someone's details (Keepers and Editors, or yourself) |
| `/relatives/<id>/remove` | Remove someone from the tree, after asking first (Keepers and Editors) |
| `/stories` | All stories |
| `/stories/<id>` | One story |
| `/stories/<id>/edit` | Edit a story (whoever told it, or Keepers and Editors) |
| `/stories/<id>/delete` | Delete a story, after asking first |
| `/add-memory` | Record a memory |
| `/write` | Write a story instead of recording it |
| `/timeline` | Timeline |
| `/map` | Map |
| `/family` | Members and invites |
| `/family/members/<id>/role` | Make a member an Editor or Storyteller (Keepers) |
| `/family/download` | Download the whole tree as a zip |
| `/account` | Change your email or password, leave or hand over a tree, delete your account |
| `/archive` | The shoebox |
| `/archive/scan` | Add a photo, record or letter |
| `/records/<id>` | One photo, record or letter and the stories that use it |

## Run it

Needs Python 3 and PostgreSQL 17.

### 1. Install PostgreSQL

On Windows, from an administrator terminal:

```
winget install --id PostgreSQL.PostgreSQL.17 --exact
```

Remember the password you choose for the `postgres` user during setup.

### 2. Create the database

```
psql -U postgres -c "CREATE USER branchspoken WITH PASSWORD 'branchspoken';"
psql -U postgres -c "CREATE DATABASE branchspoken OWNER branchspoken;"
```

If `psql` isn't found, it's in `C:\Program Files\PostgreSQL\17\bin`.

### 3. Set up the app

```
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env         # macOS/Linux: cp .env.example .env
python seed.py
flask --app app run --debug
```

Then open http://127.0.0.1:5000.

Running `python seed.py` again resets the database to the sample family. It won't run on a database where real families have signed up (anyone besides the demo accounts) unless you add `--force`.

Password reset emails are printed in the terminal running Flask until you fill in the `MAIL_` settings in `.env`.

### Updating an existing database

When `schema.sql` changes, `python seed.py` rebuilds everything but wipes it back to the sample family. To keep what's there, run this instead. It's safe to run more than once:

```
psql "postgresql://branchspoken:branchspoken@localhost:5432/branchspoken" -f upgrade.sql
```

### Demo accounts

`python seed.py` creates two accounts in the sample family, both with the password `family-stories`:

- `daniel@example.com`: Daniel, who belongs to both the Miller and Sullivan trees
- `thomas@example.com`: Thomas, Daniel's father, who started the Miller tree

To try joining, sign up through **I was invited by family** with the code `MILLER-K7QF-29XD` and the name Claire Miller. Claire is waiting on a pending invite, so the new account takes over her place in the tree.

## Tests

The tests use their own database and reset it to the sample family before every test, so they never touch your real data. Create it once:

```
psql -U postgres -c "CREATE DATABASE branchspoken_test OWNER branchspoken;"
```

Then install the test tools and run them:

```
pip install -r requirements-dev.txt
python -m pytest
```

They cover a brand-new empty site, signing up and in, account settings, the top bar and account menu, downloading a tree, resetting a forgotten password, joining from an invite, relationship words, privacy between families, saving, editing, deleting, searching and replying to stories, listening and missing recordings, places, the shoebox, adding, editing and removing relatives, changing roles, CSRF tokens, rate limits and invite codes.

## Security

- Passwords are stored as salted hashes, never as plain text.
- Changing your password signs you out everywhere else, and deleting an account signs it out at once.
- Password reset links are random, work once, expire after an hour, and only a hash of them is stored. "Forgot password?" says the same thing whether or not an email has an account.
- You only see people, stories, records and places from the family trees you belong to. Everything else returns "Not found".
- Every form that changes something carries a CSRF token, so other websites can't submit forms as you.
- Signing in, signing up and entering invite codes are rate-limited to stop guessing.
- Invite codes are long and random (`MILLER-K7QF-29XD`). A tree's Keeper can replace the code from the Family page if it gets shared.
- Responses send a Content Security Policy and other security headers, so pages only run this site's own scripts and can't be embedded elsewhere.
- Database queries use parameters, and templates escape everything people type.
- Uploads are capped at 25 MB and must really be audio or images: the file's contents are checked, not just its name.
- Uploaded files get random names, live outside `static/`, and are only served to people who can see the story, person or shoebox item they belong to.

## Putting it online (Render)

The start command is `gunicorn app:app`. It reads `gunicorn.conf.py`, which listens on Render's `PORT` and runs `WEB_CONCURRENCY` workers (2 if it's not set), one request at a time each. Set these environment variables on the web service:

| Setting | Value |
| --- | --- |
| `DATABASE_URL` | The Render PostgreSQL database's internal URL |
| `SECRET_KEY` | A long random string, e.g. from `python -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_SECURE` | `1` (Render serves the site over HTTPS) |
| `TRUST_PROXY` | `1`, so rate limits see each visitor's own address and emailed links start with `https://` |
| `UPLOAD_DIR` | A folder on a persistent disk, e.g. `/var/data/uploads` |
| `DB_POOL_SIZE` | Optional. Database connections each worker keeps open (4 if it's not set). Workers × this has to stay under the database's connection limit |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` | An email account that can send over SMTP, for password reset links |

**Uploads need a persistent disk.** A Render web service's own files are wiped on every deploy and restart, so recordings and photos saved there disappear. Add a disk to the service (Render calls it a persistent disk, mounted at e.g. `/var/data`) and point `UPLOAD_DIR` at a folder on it. If the site runs with `SESSION_COOKIE_SECURE` on and `UPLOAD_DIR` isn't set, it logs a warning at startup. To check it, upload a photo, use Manual Deploy > Restart service, and open the photo again. Render backs up the disk daily, and families can download their own copy at any time from the Family page.

The first time, create the tables by running this from the service's Shell. It leaves out the sample family and its demo accounts, so the first family to sign up starts their own tree:

```
python seed.py --empty
```

After that, never run `seed.py` again (it refuses once real families have signed up). Use `upgrade.sql` when the schema changes, so families' stories are kept:

```
psql "$DATABASE_URL" -f upgrade.sql
```

The rate limiter keeps its counts in memory, so they reset when the service restarts and aren't shared if you run more than one worker. For a bigger site, move it to Redis.

