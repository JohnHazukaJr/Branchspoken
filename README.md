# Branch Spoken

A place for families to keep the stories they tell about each other. Join your family tree, click on a relative, and read the memories other family members have shared about them.

## Features

- **Family tree**: see everyone in your family and open any relative's page. Each family line is drawn from its oldest person down, and where two lines meet through a marriage, that couple and their children get their own section. Relatives can be added in any order: grandparents on both sides, in-laws, and the next generation all find their place. Keepers and Editors add relatives, fix their details, and remove people added by mistake.
- **Relative profiles**: every story about a person in one place, and "Listen to her life", which plays every recording about them, oldest first.
- **Add a memory**: record an interview with guided questions, or write a story, and tag everyone it's about. A story about fixing a lawn mower with Grandpa shows up on both Dad's and Grandpa's pages and stays credited to whoever told it. If something on the form needs fixing, the recording is kept, so nobody has to tell it twice. Editing a story can replace or remove its recording and photo, and link words in it to something in the shoebox.
- **Remember it differently?**: add your own version of a story, and the versions link to each other.
- **Stories**: search by name, place or year, and filter by voice, photo, record or written.
- **Timeline**: births line up on their own, and Keepers and Editors add the other moments, like a wedding, a move or the year the farm was sold, and link them to the story that tells it. When a family has two lines, each gets its own side of the timeline.
- **Map**: a real map (OpenStreetMap) of the places the family has called home and the journeys between them, with the miles worked out from the pins. Keepers and Editors pin a place by searching for the town or tapping the map, and draw journeys between places. A new place typed into a story joins the family's places, ready to be pinned.
- **The shoebox**: scan or upload old photos, records and letters, and draft stories from them. Keepers and Editors can fix an item's details, replace its picture, note the story waiting in it, or remove it.
- **Family**: invite relatives with a link or code (emailed straight to them once email is set up), and Keepers choose who are Editors and Storytellers, rename the tree, and write the recorder's interview questions. Inviting someone who's already on the tree saves their spot for them, and anyone who joins without one is listed for a Keeper to place.
- **Your stories stay yours**: anyone in a tree can download all of it as a zip: every story as a text file, the original recordings, photos and scans, spreadsheets of people and records, and a `family.json` with the map and timeline too, for moving to another program. No subscription is needed to keep access.
- **Finding your way**: the Branch Spoken name at the top of every page leads home, and the account button beside it opens your page, account settings, the download and Sign out.
- **More than one family**: a person can belong to two family trees and switch between them, and each story stays with the tree it was shared in: only that tree's members see it, and only that tree's download includes it. Someone with an account joins another tree from its invite code, and takes the spot that family saved for them.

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
├── archive.py            # Adding, editing and removing photos, records and letters in the shoebox
├── events.py             # Adding, editing and removing moments on the timeline
├── places.py             # Places and journeys on the map
├── mail.py               # Sends password reset and invite emails (or prints them while trying it out)
├── storage.py            # Keeps recordings and photos in uploads/, or in a bucket online
├── requirements-dev.txt  # Adds pytest for running the tests
├── tests/                # Automated tests (pytest)
├── uploads/              # Recordings and photos families add (not in git)
├── data.py               # Sample family that seed.py loads into the database
├── family.py             # Relationships, story counts and page data
├── schema.sql            # PostgreSQL tables
├── upgrade.sql           # Brings an existing database up to date without wiping it
├── seed.py               # Creates the tables, with or without the sample family
├── gunicorn.conf.py      # Settings for running it online
├── render.yaml           # Render Blueprint: web service, uploads disk and database
├── .env.example          # Settings to copy into .env
├── requirements.txt
├── static/
│   ├── css/
│   │   └── style.css     # Styles shared by every page
│   ├── images/
│   │   └── welcome.jpg   # The welcome page's photo (see Credits)
│   ├── icons/            # App icons for the browser and home screen
│   ├── vendor/leaflet/   # Leaflet 1.9.4, which draws the map (BSD-2-Clause, see its LICENSE)
│   └── js/
│       ├── tree.js       # Switch between family trees
│       ├── filters.js    # Filter and search stories and the archive
│       ├── invite.js     # Copy the invite link and change members' roles
│       ├── share.js      # Share a relative's page
│       ├── story.js      # Follow the transcript while a story plays
│       ├── listen.js     # Play someone's recordings one after another
│       ├── write.js      # Check and preview photos, link words to the shoebox, and stop double saves, on forms
│       ├── map.js        # Draw the family map, and pick a place's pin by searching or tapping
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
│   ├── confirm-delete.html   # "Remove it?" for places and shoebox items
│   ├── add-memory.html   # Record a relative with guided interview questions
│   ├── timeline.html     # Both sides of the family on one timeline
│   ├── event-form.html   # Add or edit a moment on the timeline
│   ├── map.html          # Where the family comes from
│   ├── place-form.html   # Add or edit a place, and pin it
│   ├── journey-form.html # Add or edit a journey between two places
│   ├── family.html       # Invite relatives and see who is in the tree
│   ├── archive.html      # The shoebox: old photos, records and letters
│   ├── scan.html         # Add something to the shoebox, or edit it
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
| `/timeline/add`, `/timeline/events/<id>/edit` | Add or edit a moment, and remove it (Keepers and Editors) |
| `/map` | Map |
| `/map/places/add`, `/map/places/<id>/edit`, `/map/places/<id>/delete` | Add, edit, pin or remove a place (Keepers and Editors) |
| `/map/journeys/add`, `/map/journeys/<id>/edit` | Add or edit a journey, and remove it (Keepers and Editors) |
| `/family` | Members and invites, and tree settings for the Keeper |
| `/family/members/<id>/role` | Make a member an Editor or Storyteller (Keepers) |
| `/family/rename`, `/family/questions` | Rename the tree, or change the recorder's questions (Keepers) |
| `/family/download` | Download the whole tree as a zip |
| `/account` | Change your email or password, leave or hand over a tree, delete your account |
| `/archive` | The shoebox |
| `/archive/scan` | Add a photo, record or letter |
| `/records/<id>` | One photo, record or letter and the stories that use it |
| `/records/<id>/edit`, `/records/<id>/delete` | Edit or remove a shoebox item (Keepers and Editors) |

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

Password reset and invite emails are printed in the terminal running Flask until you fill in the `MAIL_` settings in `.env`. Until then, the Family page gives you a ready-made email or text to send an invite yourself.

The sample family's photos and recordings aren't included. Pages show their initials or a plain placeholder in their place, and you can add real ones from each person's or story's Edit page.

### Updating an existing database

When `schema.sql` changes, `python seed.py` rebuilds everything but wipes it back to the sample family. To keep what's there, run this instead. It's safe to run more than once:

```
psql "postgresql://branchspoken:branchspoken@localhost:5432/branchspoken" -f upgrade.sql
```

The latest upgrade gives every older story the tree its main person is drawn on, and moves the map to real latitude and longitude. Places pinned on the old drawing need pinning again from the Map page.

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

They cover a brand-new empty site, signing up and in, account settings, the top bar and account menu, downloading a tree, resetting a forgotten password, joining from an invite, relationship words, privacy between families, stories staying in their own tree, saving, editing, deleting, searching and replying to stories, keeping a recording when a form has a problem, listening and missing recordings, places, the map, journeys and miles, the timeline, the shoebox, renaming a tree and its interview questions, adding, editing and removing relatives, changing roles, CSRF tokens, rate limits and invite codes.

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
- Uploaded files get random names, live outside `static/`, and are only served to people who can see the story, person or shoebox item they belong to. A recording kept while a form is fixed is only served to the person who made it.
- The map's pictures come from OpenStreetMap and its town search from OpenStreetMap's Nominatim, straight from the visitor's browser. They're told which site is asking, but not which page or family. If uploads are kept in a bucket, recordings and photos load from there too, through private links that expire after an hour. Nothing else on the site talks to another service.

## Putting it online (Render)

`render.yaml` describes the whole setup (the web service, its disk for uploads, and the database), so on Render you can choose **New > Blueprint**, pick this repository, and fill in the email settings when it asks. To set it up by hand instead:

The start command is `gunicorn app:app`. It reads `gunicorn.conf.py`, which listens on Render's `PORT` and runs `WEB_CONCURRENCY` workers (2 if it's not set) with `THREADS` threads each (4 if it's not set), so a slow upload doesn't hold up other visitors. Set these environment variables on the web service:

| Setting | Value |
| --- | --- |
| `DATABASE_URL` | The Render PostgreSQL database's internal URL |
| `SECRET_KEY` | A long random string, e.g. from `python -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_SECURE` | `1` (Render serves the site over HTTPS) |
| `TRUST_PROXY` | `1`, so rate limits see each visitor's own address and emailed links start with `https://` |
| `UPLOAD_DIR` | A folder on a persistent disk, e.g. `/var/data/uploads` |
| `DB_POOL_SIZE` | Optional. Database connections each worker keeps open (4 if it's not set, one per thread). Workers × this has to stay under the database's connection limit |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` | An email account that can send over SMTP, for password reset links and invites |
| `STORAGE_BUCKET`, `STORAGE_ENDPOINT`, `STORAGE_KEY_ID`, `STORAGE_SECRET`, `STORAGE_REGION` | Optional, instead of `UPLOAD_DIR`: an S3-compatible bucket for recordings and photos (see below) |

**Uploads need a persistent disk.** A Render web service's own files are wiped on every deploy and restart, so recordings and photos saved there disappear. Add a disk to the service (Render calls it a persistent disk, mounted at e.g. `/var/data`) and point `UPLOAD_DIR` at a folder on it. If the site runs with `SESSION_COOKIE_SECURE` on and `UPLOAD_DIR` isn't set, it logs a warning at startup. To check it, upload a photo, use Manual Deploy > Restart service, and open the photo again. Render backs up the disk daily, and families can download their own copy at any time from the Family page.

**On Render's free plan, use a bucket instead.** Free web services can't have a disk, so keep uploads in an S3-compatible bucket: Cloudflare R2 and Backblaze B2 both have a free allowance. Make a private bucket and an access key that can read and write it, then set:

| Setting | Cloudflare R2 | Backblaze B2 |
| --- | --- | --- |
| `STORAGE_BUCKET` | The bucket's name | The bucket's name |
| `STORAGE_ENDPOINT` | `https://<account id>.r2.cloudflarestorage.com` | The bucket's S3 endpoint with `https://` in front, e.g. `https://s3.us-west-004.backblazeb2.com` |
| `STORAGE_KEY_ID`, `STORAGE_SECRET` | An R2 API token's Access Key ID and Secret Access Key | An application key's keyID and applicationKey |
| `STORAGE_REGION` | `auto` | The region in the endpoint, e.g. `us-west-004` |

Leave `UPLOAD_DIR` unset. The bucket stays private: when someone in the family opens a recording or photo, the site checks they're allowed to see it, then sends them to a link straight to the bucket that stops working after an hour.

The first time, create the tables by running this from the service's Shell. It leaves out the sample family and its demo accounts, so the first family to sign up starts their own tree:

```
python seed.py --empty
```

After that, never run `seed.py` again (it refuses once real families have signed up). Use `upgrade.sql` when the schema changes, so families' stories are kept:

```
psql "$DATABASE_URL" -f upgrade.sql
```

The rate limiter keeps its counts in memory, so they reset when the service restarts and aren't shared if you run more than one worker. For a bigger site, move it to Redis.

The map uses OpenStreetMap's free tile and search servers, which are fine for a family site but ask heavy users to run their own or pay for a provider. To switch, change `TILES` in `static/js/map.js` and the two OpenStreetMap addresses in `CONTENT_POLICY` in `app.py`.


## Credits

The welcome page photo is by [Ruedi von Erlach](https://unsplash.com/@hnoefclbri) on [Unsplash](https://unsplash.com/photos/ScfxEze8EZA), used under the [Unsplash License](https://unsplash.com/license).

The sample family's pictures:

- The lake cabin is by [Akshat Sharma](https://unsplash.com/@asphotographypics) on [Unsplash](https://unsplash.com/photos/LKoIimppFnc), used under the [Unsplash License](https://unsplash.com/license).
- The church for the Sullivan wedding is by [Mohan Nannapaneni](https://www.pexels.com/@mnannapaneni/) on [Pexels](https://www.pexels.com/photo/17567023/), used under the [Pexels License](https://www.pexels.com/license/).
- The train ticket, letter, birth record, recipe card, city directory and passenger list were made for this project. The people and records in them are fictional.
