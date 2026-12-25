"""Family Quiz Show server. Keeps your keys off the web page.

python3 server.py                 your Immich library if it is set in .env, otherwise four demo photos
python3 server.py --immich-demo   photos from Immich's public demo server
"""
import json
import os
import re
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

import immich

ROOT = Path(__file__).parent
SARVAM = "https://api.sarvam.ai"
PHOTOS = json.loads((ROOT / "photos.json").read_text())
IMMICH = None  # how to call Immich, when photos come from it

LANGUAGES = {
    "hi": {
        "name": "Hindi", "code": "hi-IN", "speaker": "shubh_hi_customer",
        "year": "{player}, यह फ़ोटो किस साल की है?",
        "place": "{player}, यह फ़ोटो कहाँ की है?",
        "who": "{player}, इस फ़ोटो में कौन है?",
        "steal": "यह सही नहीं है! अब मौका आपका.",
        "right": "बिल्कुल सही! जवाब है {answer}.",
        "close": "बहुत करीब! सही जवाब है {answer}.",
        "wrong": "नहीं! सही जवाब है {answer}.",
    },
    "en": {
        "name": "English", "code": "en-IN", "speaker": "shubh_en_recovery",
        "year": "{player}, which year was this photo taken?",
        "place": "{player}, where was this photo taken?",
        "who": "{player}, who is in this photo?",
        "steal": "That's not it! Now you can steal.",
        "right": "That's right! The answer is {answer}.",
        "close": "So close! The answer is {answer}.",
        "wrong": "No! The answer is {answer}.",
    },
}
POINTS = {"right": 10, "close": 5, "wrong": 0}


def setting(name):
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    match = re.search(rf"^{name}[ \t]*=(.+)$", env.read_text(), re.M) if env.exists() else None
    return match.group(1).strip().strip("\"'") if match else None


def api_key():
    return setting("SARVAM_API_KEY")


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


def listen(audio, content_type, lang):
    # No keyterms: given the player's name as a hint, it "hears" that name in silence.
    return sarvam("/speech-to-text",
                  files={"file": ("answer.webm", audio, content_type)},
                  data={"model": "saaras:v4", "language_code": lang["code"]})["transcript"]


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
                 "settled on, or null if they gave none. The year may be written in words in any language. "
                 "They may correct themselves. An unsure answer such as 'maybe 2015' still counts.", said,
                 response_format={"type": "json_schema",
                                  "json_schema": {"name": "answer", "strict": True, "schema": schema}})
    return json.loads(reply)["year"]


def judge_name(photo, said):
    """Score a place or person. Naming only the right state is close."""
    answer, state = photo[photo["ask"]], photo.get("state")
    short = answer.split(",")[0].lower()
    if said.lower().strip(" .!?") in (short, answer.lower()):
        return "right"
    if not api_key():
        if short in said.lower():
            return "right"
        return "close" if state and state.lower() in said.lower() else "wrong"
    thing = {"place": "place", "who": "person"}[photo["ask"]]
    questions = {"same": {"type": "noul", "instructions": f"Did the player name the correct {thing}?", "criteria": {
        "true": f"Their final answer is the same {thing}, in any language, script or spelling, or by another common name",
        "false": f"Their final answer is a different {thing}, is too vague, or they gave no answer"}}}
    if state:
        questions["state"] = {
            "type": "noul", "instructions": f"Did the player name {state}, or somewhere in {state}?", "criteria": {
                "true": f"Their final answer is {state} or a place in {state}, in any language, script or spelling",
                "false": f"Their final answer is not in {state}, or they gave no answer"}}
    answers = sarvam("/v2/systemone", json={
        "model": "sarvam-prism",
        "state": f"Correct {thing}: {answer}\nThe player said: {said}",
        "questions": questions,
    })["answers"]
    if answers["same"]["noul"] > 0.5:
        return "right"
    return "close" if state and answers["state"]["noul"] > 0.5 else "wrong"


def judge(photo, said):
    if photo["ask"] != "year":
        return judge_name(photo, said)
    year = final_year(said)
    if year is None:
        return "wrong"
    return {0: "right", 1: "close"}.get(abs(year - photo["year"]), "wrong")


MOODS = {
    "right": "They got this one question right. Be delighted by the answer. Do not mention winning, victory or the game",
    "close": "They were very close, but not exact. Make them smile about how near they were",
    "wrong": "Their guess was wrong. Make a light, kind joke about the guess itself",
}


def reaction(photo, player, said, verdict, lang):
    """The result in fixed words, because the model sometimes gets it backwards, then a remark from the model."""
    answer = str(photo[photo["ask"]])
    result = lang[verdict].format(answer=answer)
    if not api_key():
        return result
    remark = chat(
        f"You are the witty host of a family quiz show, talking to {player}. The result has just been announced. "
        f"{MOODS[verdict]}, in one spoken sentence in {lang['name']} of at most 12 words. "
        "Do not repeat the result or the answer, and do not say whether they were right or wrong. No pet names, no scolding. "
        "Never invent facts about the photo or the family. No emoji or stage directions."
        + (" Write Hindi in Devanagari, use the respectful आप and avoid words that depend on their gender."
           if lang["code"] == "hi-IN" else ""),
        f"Question: {photo['ask']} of the photo\nThey said: {said}\nCorrect answer: {answer}")
    # A remark that names some other year would confuse everyone.
    if set(re.findall(r"\d{4}", remark)) - {answer, *re.findall(r"\d{4}", said)}:
        return result
    return f"{result} {remark}"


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

    def send_photo(self, number):
        try:
            photo = PHOTOS[number]
            if "file" in photo:
                body, content_type = (ROOT / "photos" / photo["file"]).read_bytes(), "image/jpeg"
            else:
                body, content_type = immich.image(IMMICH, photo["id"])
        except Exception as e:
            return self.send_json({"error": f"{type(e).__name__}: {e}"}, 502)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/photos":
            self.send_json({"voice": bool(api_key()),
                            "photos": [{"id": i, "credit": p["credit"]} for i, p in enumerate(PHOTOS)]})
        elif re.fullmatch(r"/api/photo/\d+", self.path):
            self.send_photo(int(self.path.rsplit("/", 1)[1]))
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
                    said = listen(body, content_type.split(";")[0], lang)
                    lap("listen")
                    if not said:
                        return self.send_json({"said": ""})  # the player keeps their turn
                verdict = judge(photo, said)
                lap("judge")
                # "next" and "next_lang" are only sent when another player can still steal.
                steal = verdict == "wrong" and "next" in query
                if steal:
                    lang = LANGUAGES[query["next_lang"]]
                    text = f'{lang["steal"]} {lang[photo["ask"]].format(player=query["next"])}'
                else:
                    text = reaction(photo, player, said, verdict, lang)
                lap("write")
                audio = speak(text, lang) if api_key() else None
                lap("speak")
                self.send_json({"said": said, "verdict": verdict, "points": POINTS[verdict],
                                "steal": steal, "text": text, "audio": audio, "times": times,
                                "answer": None if steal else photo[photo["ask"]]})
            else:
                self.send_json({"error": "not found"}, 404)
        except Exception as e:
            self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)


if __name__ == "__main__":
    if "--immich-demo" in sys.argv:
        IMMICH = immich.demo()
    elif setting("IMMICH_HELPER"):
        IMMICH = immich.with_helper(setting("IMMICH_HELPER"))
    elif setting("IMMICH_URL"):
        IMMICH = immich.with_key(setting("IMMICH_URL"), setting("IMMICH_API_KEY"))
    if IMMICH:
        PHOTOS = immich.load(IMMICH)
        if not PHOTOS:
            sys.exit("Immich has no photos with a place, a reliable date or a named person.")
    print(f"{len(PHOTOS)} photos from {'Immich' if IMMICH else 'the demo set'}")
    print("Quiz: http://localhost:8000")
    print("Voice is " + ("on" if api_key() else "OFF: add SARVAM_API_KEY to .env. Typed answers still work."))
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
