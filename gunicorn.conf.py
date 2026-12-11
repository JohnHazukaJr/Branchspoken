"""Settings gunicorn reads when it starts (gunicorn app:app).

Each request reads its own copy of the family from the database (family.py
keeps it on flask.g), so a worker can serve several requests at once. Threads
keep a slow upload from holding up everyone else on the same worker.
"""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = int(os.environ.get("THREADS", "4"))
worker_class = "gthread"
timeout = 60          # big uploads on slow connections
accesslog = "-"       # request log in the host's console
