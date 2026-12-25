"""Turns an Immich library into quiz questions. Only reads from the library."""
import random

import requests

DEMO_URL = "https://demo.immich.app"


def demo_session():
    """Immich's public demo server, using the login it publishes."""
    session = requests.Session()
    r = session.post(DEMO_URL + "/api/auth/login", json={"email": "demo@immich.app", "password": "demo"}, timeout=15)
    r.raise_for_status()
    session.headers["Authorization"] = "Bearer " + r.json()["accessToken"]
    return session


def key_session(key):
    session = requests.Session()
    session.headers["x-api-key"] = key
    return session


def to_question(asset):
    """A quiz photo, or None if Immich doesn't know enough to have a reliable answer."""
    exif = asset.get("exifInfo") or {}
    people = asset.get("people") or []
    photo = {"id": asset["id"], "credit": "Immich"}
    kinds = []
    if exif.get("city"):
        photo["place"] = ", ".join(filter(None, [exif["city"], exif.get("country")]))
        kinds.append("place")
    # Forwarded and scanned photos usually lose the camera details, and their dates can't be trusted.
    if exif.get("dateTimeOriginal") and exif.get("make"):
        photo["year"] = int(asset["localDateTime"][:4])
        kinds.append("year")
    if len(people) == 1 and people[0].get("name"):
        photo["who"] = people[0]["name"]
        kinds = ["who"]  # rarer than the others, so use it whenever we can
    if not kinds:
        return None
    return {**photo, "ask": random.choice(kinds)}


def load(url, session):
    r = session.post(url + "/api/search/random", timeout=30,
                     json={"type": "IMAGE", "size": 1000, "withExif": True, "withPeople": True})
    r.raise_for_status()
    return [q for q in map(to_question, r.json()) if q]


def image(url, session, asset_id):
    r = session.get(f"{url}/api/assets/{asset_id}/thumbnail", params={"size": "preview"}, timeout=20)
    r.raise_for_status()
    return r.content, r.headers["Content-Type"]
