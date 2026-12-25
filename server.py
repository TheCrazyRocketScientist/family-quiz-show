"""Family Quiz Show server. Keeps the Sarvam key off the web page. Run: python3 server.py"""
import json
import os
import re
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

ROOT = Path(__file__).parent
SARVAM = "https://api.sarvam.ai"
PHOTOS = json.loads((ROOT / "photos.json").read_text())

LANGUAGES = {
    "hi": {
        "name": "Hindi", "code": "hi-IN", "speaker": "shubh_hi_customer",
        "year": "{player}, यह फ़ोटो किस साल की है?",
        "place": "{player}, यह फ़ोटो कहाँ की है?",
        "right": "बिल्कुल सही! जवाब है {answer}.",
        "close": "बहुत करीब! सही जवाब है {answer}.",
        "wrong": "नहीं! सही जवाब है {answer}.",
    },
    "en": {
        "name": "English", "code": "en-IN", "speaker": "shubh_en_recovery",
        "year": "{player}, which year was this photo taken?",
        "place": "{player}, where was this photo taken?",
        "right": "That's right! The answer is {answer}.",
        "close": "So close! The answer is {answer}.",
        "wrong": "No! The answer is {answer}.",
    },
}
POINTS = {"right": 10, "close": 5, "wrong": 0}


def api_key():
    if os.environ.get("SARVAM_API_KEY"):
        return os.environ["SARVAM_API_KEY"]
    env = ROOT / ".env"
    match = re.search(r"^SARVAM_API_KEY=(.+)$", env.read_text(), re.M) if env.exists() else None
    return match.group(1).strip().strip("\"'") if match else None


def sarvam(path, **kwargs):
    r = requests.post(SARVAM + path, headers={"api-subscription-key": api_key()}, timeout=20, **kwargs)
    if not r.ok:
        raise RuntimeError(f"Sarvam {path} returned {r.status_code}: {r.text[:300]}")
    return r.json()


def speak(text, lang):
    return sarvam("/text-to-speech", json={
        "text": text, "language_code": lang["code"], "speaker": lang["speaker"],
        "model": "bulbul:v4-flash", "output_audio_codec": "mp3", "enable_preprocessing": True,
    })["audios"][0]


def listen(audio, content_type, lang, player):
    # Place names are deliberately not sent as hints: that could bias it towards the answer.
    return sarvam("/speech-to-text",
                  files={"file": ("answer.webm", audio, content_type)},
                  data={"model": "saaras:v4", "language_code": lang["code"], "keyterms": [player]})["transcript"]


def chat(system, user, **extra):
    reply = sarvam("/v2/chat/completions", json={
        "model": "sarvam-105b-conversations", "max_tokens": 120,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **extra,
    })
    return reply["choices"][0]["message"]["content"].strip()


def final_year(said):
    """The year a player settled on. Only asks the model when it isn't obvious."""
    years = re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", said)
    if len(set(years)) == 1:
        return int(years[0])
    if not api_key():
        return int(years[-1]) if years else None
    schema = {"type": "object", "properties": {"year": {"type": ["integer", "null"]}},
              "required": ["year"], "additionalProperties": False}
    reply = chat("A quiz player was asked which year a photo was taken. Return the four-digit year they finally "
                 "settled on, or null if they gave none. They may correct themselves. Do not guess.", said,
                 response_format={"type": "json_schema",
                                  "json_schema": {"name": "answer", "strict": True, "schema": schema}})
    return json.loads(reply)["year"]


def same_place(said, place):
    if place.lower() in said.lower():
        return True
    if not api_key():
        return False
    answer = sarvam("/v2/systemone", json={
        "model": "sarvam-prism",
        "state": f"Correct place: {place}\nThe player said: {said}",
        "questions": {"same": {"type": "noul", "instructions": "Did the player name the correct place?", "criteria": {
            "true": "Their final answer is the same place, in any language, spelling, or older or local name",
            "false": "Their final answer is a different place, only a wider region, or no place at all"}}},
    })
    return answer["answers"]["same"]["noul"] > 0.5


def judge(photo, said):
    if photo["ask"] == "place":
        return "right" if same_place(said, photo["place"]) else "wrong"
    year = final_year(said)
    if year is None:
        return "wrong"
    return {0: "right", 1: "close"}.get(abs(year - photo["year"]), "wrong")


def reaction(photo, player, said, verdict, lang):
    answer = str(photo[photo["ask"]])
    if not api_key():
        return lang[verdict].format(answer=answer)
    line = chat(
        f"You host a family quiz show. Reply with one short, playful spoken sentence in {lang['name']}, under 20 words. "
        "Say whether they were right and give the correct answer. Tease gently. "
        "Use only the facts given and never invent family details. No emoji or stage directions."
        + (" Write Hindi in Devanagari." if lang["code"] == "hi-IN" else ""),
        f"Player: {player}\nThey said: {said}\nVerdict: {verdict}\nCorrect answer: {answer}")
    # The model must never announce a different answer from the one we scored.
    return line if photo["ask"] == "place" or answer in line else lang[verdict].format(answer=answer)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "static"), **kwargs)

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/photos":
            self.send_json({"voice": bool(api_key()),
                            "photos": [{"file": p["file"], "credit": p["credit"]} for p in PHOTOS]})
        else:
            super().do_GET()

    def do_POST(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        times, last = {}, time.monotonic()

        def lap(name):
            nonlocal last
            now = time.monotonic()
            times[name], last = round(now - last, 2), now

        try:
            photo, player, lang = PHOTOS[int(query["photo"])], query["player"], LANGUAGES[query["lang"]]
            if url.path == "/api/ask":
                text = lang[photo["ask"]].format(player=player)
                audio = speak(text, lang) if api_key() else None
                lap("speak")
                self.send_json({"text": text, "audio": audio, "times": times})
            elif url.path == "/api/answer":
                content_type = self.headers.get("Content-Type", "")
                if content_type.startswith("text/plain"):
                    said = body.decode()
                else:
                    said = listen(body, content_type.split(";")[0], lang, player)
                    lap("listen")
                verdict = judge(photo, said)
                lap("judge")
                text = reaction(photo, player, said, verdict, lang)
                lap("write")
                audio = speak(text, lang) if api_key() else None
                lap("speak")
                self.send_json({"said": said, "verdict": verdict, "points": POINTS[verdict],
                                "text": text, "audio": audio, "times": times})
            else:
                self.send_json({"error": "not found"}, 404)
        except Exception as e:
            self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)


if __name__ == "__main__":
    print("Quiz: http://localhost:8000")
    print("Voice is " + ("on" if api_key() else "OFF: add SARVAM_API_KEY to .env. Typed answers still work."))
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
