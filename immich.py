"""Turns an Immich library into quiz questions. Only reads from the library."""
import json
import os
import subprocess
from collections import Counter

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


def to_question(asset, home=None):
    """A quiz photo, or None if Immich doesn't know enough to have a reliable answer.

    home is a city to never ask about, because the answer would nearly always be the same."""
    exif = asset.get("exifInfo") or {}
    people = asset.get("people") or []
    photo = {"id": asset["id"], "credit": "Immich"}
    ask = None
    if exif.get("city") and exif["city"] != home:
        photo["place"] = ", ".join(dict.fromkeys(filter(None, [exif["city"], exif.get("state"), exif.get("country")])))
        photo["state"] = exif.get("state")
    # Forwarded and scanned photos usually lose the camera details, and their dates can't be trusted.
    if exif.get("dateTimeOriginal") and exif.get("make"):
        photo["year"] = int(asset["localDateTime"][:4])
        ask = "year"
    # Places and names are rarer than years, so ask about those whenever we can.
    if "place" in photo:
        ask = "place"
    if len(people) == 1 and people[0].get("name"):
        photo["who"] = people[0]["name"]
        ask = "who"
    return {**photo, "ask": ask} if ask else None


def home_city(assets):
    """The city that more than a third of the located photos come from, if there is one."""
    cities = Counter(a["exifInfo"]["city"] for a in assets if (a.get("exifInfo") or {}).get("city"))
    city, count = next(iter(cities.most_common(1)), (None, 0))
    return city if count > cities.total() / 3 else None


def load(call):
    assets = json.loads(call("POST", "/search/random",
                             {"type": "IMAGE", "size": 1000, "withExif": True, "withPeople": True}))
    home = home_city(assets)
    return balance([q for q in (to_question(a, home) for a in assets) if q])


def balance(questions):
    """Nearly every photo has a year, so keep only as many of those as there are other questions, or 20."""
    years = [q for q in questions if q["ask"] == "year"]
    others = [q for q in questions if q["ask"] != "year"]
    return others + years[:max(20, len(others))]


def image(call, asset_id):
    body = call("GET", f"/assets/{asset_id}/thumbnail?size=preview")
    return body, "image/webp" if body[8:12] == b"WEBP" else "image/jpeg"
