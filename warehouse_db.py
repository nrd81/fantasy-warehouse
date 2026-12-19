"""Shared connection settings for the scripts that run on the homelab host.

``dsn()`` returns ``DATABASE_URL`` when it is set (the documented way to point the
pipeline at any PostgreSQL database). When it is not set it falls back to the
original homelab behaviour: build the URL from the password file kept outside the
repository. The file is read lazily, so importing a script never touches the
filesystem or the database.
"""
import os
import urllib.parse

HOME = os.path.expanduser("~")
PASSWORD_FILE = f"{HOME}/docker-apps/secrets/postgres_central_password"


def dsn():
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    with open(PASSWORD_FILE) as fh:
        pw = fh.read().strip()
    return f"postgresql://dingwall:{urllib.parse.quote(pw, safe='')}@127.0.0.1:5432/dingwall_hub"
