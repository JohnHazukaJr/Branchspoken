"""Settings gunicorn reads when it starts (gunicorn app:app).

Each worker handles one request at a time: family.py keeps the family being
shown in module variables, so they must not be shared between threads.
Add workers, not threads, to handle more visitors.
"""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = 1
worker_class = "sync"
timeout = 60          # big uploads on slow connections
accesslog = "-"       # request log in the host's console
