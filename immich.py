"""Offers photos from an Immich library. Only reads from the library."""
import json
import os
import subprocess

import requests

DEMO_URL = "https://demo.immich.app"


def demo():
    """Immich's public demo server, using the login it publishes."""
    session = requests.Session()
    r = session.post(DEMO_URL + "/api/auth/login", json={"email": "demo@immich.app", "password": "demo"}, timeout=15)
    r.raise_for_status()
    session.headers["Authorization"] = "Bearer " + r.json()["accessToken"]
    return web(DEMO_URL, session)


def with_key(url, key):
    session = requests.Session()
    session.headers["x-api-key"] = key
    return web(url.rstrip("/"), session)


def web(url, session):
    def call(method, path, body=None):
        r = session.request(method, url + "/api" + path, json=body, timeout=30)
        r.raise_for_status()
        return r.content
    return call


def with_helper(command):
    """A command that holds the key itself, run as: command METHOD /path [json]."""
    def call(method, path, body=None):
        args = [os.path.expanduser(command), method, path] + ([json.dumps(body)] if body else [])
        return subprocess.run(args, capture_output=True, check=True, timeout=30).stdout
    return call


def some_photos(call):
    """A dozen random camera photos to choose from. Screenshots and forwards rarely have camera details."""
    assets = json.loads(call("POST", "/search/random", {"type": "IMAGE", "size": 60, "withExif": True}))
    return [a["id"] for a in assets if (a.get("exifInfo") or {}).get("make")][:12]


def image(call, asset_id):
    body = call("GET", f"/assets/{asset_id}/thumbnail?size=preview")
    return body, "image/webp" if body[8:12] == b"WEBP" else "image/jpeg"
