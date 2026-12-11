"""Download a whole family tree as a zip: everyone, every story, every recording, photo and record.

A family's stories are theirs to keep. The zip opens without Branch Spoken:
plain text stories, spreadsheets of people and records, the original files, and
family.json with everything in it for moving to another program later.
"""

import csv
import io
import json
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

import accounts
import family as fam
import storage

STATIC_DIR = Path(__file__).with_name("static")

README = """{name}
Downloaded from Branch Spoken on {today}.

people.csv     Everyone on the tree, with their dates and parents
stories/       Every story as a text file, with its recording or photo beside it
archive.csv    The shoebox: photos, records and letters, with the scans in archive/
family.json    All of the above, plus the map and timeline, in one file for moving to another program

{missing}"""


def slug(text):
    """A file name from a title: 'Ruth's First Winter' -> 'ruth-s-first-winter'."""
    return accounts.slug(text) or "untitled"


def _cells(values):
    """A spreadsheet row. Text starting with = + - or @ is shown as text, so a
    name typed into the tree can never run as a formula when the file is opened."""
    return ["'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v for v in values]


def _sample_file(path):
    """Where one of the sample family's files lives in static/, or None if it isn't there."""
    found = STATIC_DIR / path
    return found if found.is_file() else None


def _name(person_id):
    p = fam.state().people.get(person_id)
    return f"{p['first']} {p['last']}" if p else ""


def family_zip(family_id):
    """The family as a zip file, open and ready to send. The caller closes it."""
    family = fam.state().families[family_id]
    people_ids = fam.tree_and_members(family_id)
    people_ids = sorted(people_ids, key=lambda pid: (fam.state().people[pid]["last"], fam.state().people[pid]["first"]))
    stories = sorted((sid for sid, s in fam.state().stories.items() if s["family"] == family_id),
                     key=lambda sid: fam.state().stories[sid]["added"])
    records = [rid for rid, r in fam.state().records.items() if r["family"] == family_id]
    missing = []

    out = tempfile.SpooledTemporaryFile(max_size=20 * 1024 * 1024)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:

        def add_file(path, folder, stem):
            """Copy a recording, photo or scan in. Returns its name in the zip."""
            if not path:
                return None
            upload = path.removeprefix("uploads/") if path.startswith("uploads/") else None
            found = None if upload else _sample_file(path)
            if not (storage.exists(upload) if upload else found):
                missing.append(f"{stem} ({path})")
                return None
            name = f"{folder}/{stem}{Path(path).suffix.lower()}"
            # sound and pictures are already compressed
            if found:
                z.write(found, name, compress_type=zipfile.ZIP_STORED)
            else:
                entry = zipfile.ZipInfo(name, date_time=datetime.now().timetuple()[:6])
                entry.compress_type = zipfile.ZIP_STORED
                with z.open(entry, "w") as out:
                    storage.copy_to(upload, out)
            return name

        # people
        people = []
        rows = io.StringIO()
        sheet = csv.writer(rows)
        sheet.writerow(["First name", "Last name", "Born", "Birthplace", "Died", "Deathplace",
                        "Parents", "Husband or wife", "Photo"])
        for pid in people_ids:
            p = fam.state().people[pid]
            photo = add_file(p.get("photo"), "people", slug(f"{p['first']} {p['last']} {pid}"))
            parents = [_name(parent) for parent in p.get("parents", [])]
            spouse = _name(p.get("spouse"))
            sheet.writerow(_cells([p["first"], p["last"], p.get("born") or "", p.get("birthplace") or "",
                                   p.get("died") or "", p.get("deathplace") or "", "; ".join(parents), spouse,
                                   photo or ""]))
            people.append({"id": pid, "first_name": p["first"], "last_name": p["last"], "sex": p.get("sex"),
                           "born": p.get("born"), "birthplace": p.get("birthplace"), "died": p.get("died"),
                           "deathplace": p.get("deathplace"), "parents": p.get("parents", []),
                           "spouse": p.get("spouse"), "photo": photo})
        z.writestr("people.csv", "﻿" + rows.getvalue())    # the mark makes Excel read accents right

        # stories
        story_list, used = [], set()
        for sid in stories:
            s = fam.state().stories[sid]
            stem = base = slug(f"{s.get('year') or ''} {s['title']}")
            count = 1
            while stem in used:     # two stories with the same title
                count += 1
                stem = f"{base}-{count}"
            used.add(stem)
            audio = add_file(s.get("audio"), "stories", stem)
            photo = add_file(s.get("photo"), "stories", stem + "-photo")
            place = fam.state().places.get(s.get("place"), {}).get("name")
            about = ", ".join(_name(pid) for pid in s["subjects"])
            lines = [s["title"], "=" * len(s["title"]), "",
                     f"About: {about}",
                     f"{fam.VERBS[s['type']]}: {_name(s['teller']) or 'the records'}"]
            if s.get("year"):
                lines.append(f"Year: {s['year']}")
            if place:
                lines.append(f"Place: {place}")
            if audio:
                lines.append(f"Recording: {audio.split('/')[-1]}")
            if photo:
                lines.append(f"Photo: {photo.split('/')[-1]}")
            lines += ["", *[paragraph.strip() for paragraph in "\n\n".join(s["body"]).split("\n\n")]]
            z.writestr(f"stories/{stem}.txt", "\n".join(lines).replace("\n\n\n", "\n\n") + "\n")
            story_list.append({"id": sid, "title": s["title"], "type": s["type"], "teller": s["teller"],
                               "about": s["subjects"], "year": s.get("year"), "place": place,
                               "added": str(s["added"]), "text": "\n\n".join(s["body"]),
                               "recording": audio, "photo": photo, "records": s.get("records", [])})

        # the shoebox
        record_list = []
        rows = io.StringIO()
        sheet = csv.writer(rows)
        sheet.writerow(["Title", "Kind", "Year", "People", "Description", "Scan"])
        for rid in records:
            r = fam.state().records[rid]
            scan = add_file(r.get("image"), "archive", slug(f"{r['title']} {rid}"))
            sheet.writerow(_cells([r["title"], r["kind"], r.get("year") or "", r.get("people") or "",
                                   r.get("alt") or "", scan or ""]))
            record_list.append({"id": rid, "title": r["title"], "kind": r["kind"], "year": r.get("year"),
                                "people": r.get("people"), "description": r.get("alt"), "scan": scan})
        z.writestr("archive.csv", "﻿" + rows.getvalue())

        z.writestr("family.json", json.dumps({
            "family": family["name"],
            "downloaded": date.today().isoformat(),
            "people": people,
            "stories": story_list,
            "archive": record_list,
            "places": [{"name": p["name"], "years": p.get("years"), "families": p.get("families"),
                        "latitude": p.get("lat"), "longitude": p.get("lng")}
                       for p in fam.state().places.values() if p["family"] == family_id],
            "journeys": [{"year": j["year"], "from": fam.state().places[j["from"]]["name"], "to": fam.state().places[j["to"]]["name"],
                          "text": j["text"]}
                         for j in fam.state().journeys if j["family"] == family_id],
            "timeline": [{"year": e["year"], "title": e["title"], "note": e.get("note")}
                         for e in fam.state().events if e["family"] == family_id],
        }, indent=2, ensure_ascii=False))

        note = ""
        if missing:
            note = "These files couldn't be found on the server, so they aren't included:\n" + \
                   "\n".join(f"  {m}" for m in missing) + "\n"
        z.writestr("README.txt", README.format(name=family["name"], today=date.today().isoformat(), missing=note))

    out.seek(0)
    return out
