"""Family Quiz Show server. Keeps your keys and your family's photos on this computer.

python3 server.py                 offers photos from your Immich library if it is set in .env
python3 server.py --immich-demo   offers photos from Immich's public demo server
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
import memories

ROOT = Path(__file__).parent
SARVAM = "https://api.sarvam.ai"
IMMICH = None  # how to call Immich, when it is set up
HOSTS = ("localhost:8000", "127.0.0.1:8000")
# The browser itself blocks these pages from sending anything to any other site.
ONLY_HERE = ("default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
             "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; form-action 'self'; frame-ancestors 'none'")

LANGUAGES = {
    "hi": {
        "name": "Hindi", "code": "hi-IN", "speaker": "shubh_hi_customer",
        "ask": "{player}, {amount} के लिए आपका सवाल. {q}",
        "lock": "आपने कहा {pick}, {option}. लॉक कर दें?",
        "unlock": "ठीक है, सोच लीजिए. आपका जवाब क्या है?",
        "unsure": "आराम से सोचिए. जवाब ए, बी, सी या डी में दीजिए.",
        "unsure_lock": "लॉक कर दें? हाँ या नहीं?",
        "fifty": "दो गलत जवाब हटा दिए. अब बताइए, कौन सा?",
        "family": "परिवार से पूछिए! आपके पास तीस सेकंड हैं, और मैं सुन नहीं रहा.",
        "used": "यह लाइफ़लाइन इस्तेमाल हो चुकी है. आपका जवाब क्या है?",
        "end": "खेल ख़त्म! आपके परिवार ने जीते {amount}. सबको बहुत बधाई!",
        "right": "बिल्कुल सही जवाब!",
        "wrong": "ओह, यह गलत है. सही जवाब है {pick}, {option}.",
    },
    "en": {
        "name": "English", "code": "en-IN", "speaker": "shubh_en_recovery",
        "ask": "{player}, for {amount}, here is your question. {q}",
        "lock": "You said {pick}, {option}. Shall I lock it?",
        "unlock": "No problem, think again. What's your answer?",
        "unsure": "Take your time. Tell me A, B, C or D.",
        "unsure_lock": "Shall I lock it? Yes or no?",
        "fifty": "Two wrong answers are gone. So, which one is it?",
        "family": "Ask your family! You have thirty seconds, and I'm not listening.",
        "used": "You've already used that lifeline. What's your answer?",
        "end": "And that's the game! Your family has won {amount}. Well played, everyone!",
        "right": "That's the right answer!",
        "wrong": "Oh no, that's not it. The right answer is {pick}, {option}.",
    },
}

QUESTION = {
    "type": "object", "required": ["q", "options"], "additionalProperties": False,
    "properties": {"q": {"type": "string"},
                   "options": {"type": "array", "items": {"type": "string"}, "minItems": 4, "maxItems": 4}},
}
DRAFT = {"type": "object", "required": ["en", "hi"], "additionalProperties": False, "properties": {"en": QUESTION, "hi": QUESTION}}
NOTES = {
    "type": "object", "required": ["facts", "people"], "additionalProperties": False,
    "properties": {name: {"type": "array", "items": {"type": "string"}} for name in ("facts", "people")},
}


def setting(name):
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    match = re.search(rf"^{name}[ \t]*=(.+)$", env.read_text(), re.M) if env.exists() else None
    return match.group(1).strip().strip("\"'") if match else None


def api_key():
    return setting("SARVAM_API_KEY")


# Everything sent to Sarvam goes through here. It is only ever speech or text, never a photo.
def sarvam(path, **kwargs):
    if not api_key():
        raise RuntimeError("Add SARVAM_API_KEY to .env first.")
    r = requests.post(SARVAM + path, headers={"api-subscription-key": api_key()}, timeout=30, **kwargs)
    if not r.ok:
        raise RuntimeError(f"Sarvam {path} returned {r.status_code}: {r.text[:300]}")
    return r.json()


def speak(text, lang):
    if not api_key():
        return None
    return sarvam("/text-to-speech", json={
        "text": text, "language_code": lang["code"], "speaker": lang["speaker"],
        "model": "bulbul:v4-flash", "output_audio_codec": "mp3", "enable_preprocessing": True,
    })["audios"][0]


def listen(audio, content_type, code):
    # No keyterms: given a name as a hint, it "hears" that name in silence.
    return sarvam("/speech-to-text", files={"file": ("speech.webm", audio, content_type)},
                  data={"model": "saaras:v4", "language_code": code})["transcript"]


def chat(system, user, max_tokens=120, **extra):
    reply = sarvam("/v2/chat/completions", json={
        "model": "sarvam-105b-conversations", "max_tokens": max_tokens,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **extra,
    })
    return reply["choices"][0]["message"]["content"].strip()


def as_json(system, user, name, schema):
    return json.loads(chat(system, user, max_tokens=1200, response_format={
        "type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}))


def notes(memory):
    """What goes in the memory book, from what the game master said about a photo."""
    return as_json("The user describes a family photo. Return:\n"
                   "facts: everything they said, as short standalone English sentences with names. Add nothing they did not say.\n"
                   "people: the names of the people they mentioned, in English letters.",
                   " ".join(memory["said"]), "notes", NOTES)


RESPECT = ("Real family members, including elders, are listening. Be warm and respectful to all of them: call them exactly what the family calls them, "
           "with correct Hindi spelling (मौसा जी, मौसी जी, मामा जी, चाचा जी, बुआ जी, नानी जी), "
           "and never insult a person, mock their looks or age, or put them next to an animal or an object. ")


def draft(memory, other_than=None):
    """A question in both languages, from what the game master said about a photo."""
    told = {"game master said": memory["said"], "part of the photo is highlighted for the players": memory["mark"],
            "names in this family": memories.people(), "background from other photos": memories.all_facts(besides=memory["id"])[-30:]}
    if other_than:
        told["already asked"] = {"question": other_than["en"]["q"], "answer": other_than["en"]["options"][0]}
    for _ in range(5):
        question = as_json(
            "You prepare a family quiz about one photo, from what the game master said about it. Return:\n"
            "en: one multiple-choice question about the photo, in English, with 4 options of at most 5 words each. "
            "The FIRST option is the correct answer and must come from what they said. The other three are wrong, but someone who knows "
            "this family could believe them: they fit the place, time, occasion and people in the story. "
            "All four must be the same kind of answer: four people for who, four places for where, four things for what, four reasons "
            "for why. For who, use other people from this family, then relations such as Chacha ji or Bua ji. If the true answer to a who "
            "question is not a person, ask something else. Use the background only for believable wrong answers, never for the correct one. "
            + RESPECT + "If they dictated a question, use it. Never give the answer away in the question. "
            + ("Ask about a DIFFERENT fact from the one already asked, so the correct answer is different too.\n"
               if other_than else "Prefer the detail the family will most enjoy remembering.\n") +
            "hi: exactly the same question and options in the same order, in natural spoken Hindi. Write every word in Devanagari, "
            "including names and English words.",
            json.dumps(told, ensure_ascii=False), "quiz", DRAFT)
        if sound(memory, question, other_than):
            return question
    raise ValueError("Saved the story, but couldn't make a good question from it. Tell me a bit more about this photo.")


def sound(memory, question, other_than):
    """Whether a drafted question is fit to ask. The model that writes them invents answers now and then."""
    try:
        check(question)
    except ValueError:
        return False
    # English letters inside Hindi words, which the host then can't say.
    if re.search("[A-Za-z]", question["hi"]["q"] + "".join(question["hi"]["options"])):
        return False
    if re.search("[\u0900-\u097f]", question["en"]["q"] + "".join(question["en"]["options"])) or "माउसा" in str(question["hi"]):
        return False
    q, (right, *wrong) = question["en"]["q"], question["en"]["options"]
    tests = {
        "stated": f'Does the story clearly say that the answer to "{q}" is "{right}"?',
        "misfit": "Does any of the four answers fail to fit the question grammatically, such as an event or a date offered "
                  "for a who question?",
        "rude": "Would any answer embarrass or insult a family elder, such as an animal or an object offered next to a person's name, "
                "or a joke about someone's looks or age?",
    }
    answers = sarvam("/v2/systemone", json={
        "model": "sarvam-prism", "state": {"story": " ".join(memory["said"]), "question": q, "answers": [right, *wrong]},
        "questions": {k: {"type": "noul", "instructions": t} for k, t in tests.items()},
    })["answers"]
    if other_than and right.lower() == other_than["en"]["options"][0].lower():
        return False
    # Measured on 17 good and bad examples: good ones scored 0.95 or more, and 0.04 or less.
    return answers["stated"]["noul"] > 0.9 and answers["misfit"]["noul"] < 0.5 and answers["rude"]["noul"] < 0.3


def check(question):
    for lang in ("en", "hi"):
        options = [o.strip() for o in question[lang]["options"]]
        if not question[lang]["q"].strip() or len(options) != 4 or len({o.lower() for o in options}) != 4 or not all(options):
            raise ValueError("A question needs four different answers. Try again, or edit it.")


def understand(said, options, stage):
    """What the player wants: A-D, fifty, family, repeat, yes, no or unsure."""
    plain = said.lower().strip(" .!?।")
    for letter, option in options.items():
        if plain in (letter.lower(), "option " + letter.lower(), option.lower()):
            return letter
    if not api_key():
        return {"yes": "yes", "no": "no", "50:50": "fifty", "fifty fifty": "fifty", "family": "family"}.get(plain, "unsure")
    moves = {letter: f"Their answer is {letter}: {option}" for letter, option in options.items()}
    if stage == "lock":
        moves |= {"yes": "They agree: yes, okay, sure, lock it", "no": "They do not agree: no, wait, stop, change it"}
    else:
        moves |= {"fifty": "Use the 50:50 lifeline", "family": "Ask the family for help", "repeat": "Hear the question again"}
    moves["unsure"] = "Still thinking, talking to someone else, or none of these"
    answer = sarvam("/v2/systemone", json={
        "model": "sarvam-prism",
        "state": f"Quiz options: {json.dumps(options, ensure_ascii=False)}\nThe player said: {said}",
        "questions": {"move": {"type": "choice", "criteria": moves,
                               "instructions": ("The host asked: shall I lock your answer? " if stage == "lock" else "The host asked for an answer. ")
                               + "What does the player want to do? They may speak any language."}},
    })["answers"]["move"]
    return answer["choice"] if answer["probabilities"][answer["choice"]] >= 0.6 else "unsure"


def remark(memory, player, option, right, lang):
    """One line from the host after the answer, using what the family has told us."""
    if not api_key():
        return ""
    mood = "They got it right. Be delighted" if right else "They got it wrong. Joke kindly about the guess"
    older = memories.all_facts(besides=memory["id"])[-30:]
    line = chat(
        f"You are the witty host of a family quiz show, talking to {player}. The result has just been announced. {mood}, "
        f"and bring up the story behind the photo, in one spoken sentence in {lang['name']} of at most 20 words. "
        "If one of the older family stories makes a good running joke, you may use it. "
        "Use only the facts given and never invent any. Do not repeat the result, and do not mention winning or money. "
        "No pet names, no scolding, no emoji. " + RESPECT
        + (" Write only in Devanagari, use the respectful आप and avoid words that depend on their gender."
           if lang["code"] == "hi-IN" else ""),
        json.dumps({"facts about this photo": memory["facts"], "they answered": option,
                    "older family stories": older}, ensure_ascii=False))
    return line if honest(line, memory["facts"] + older) else ""


def honest(line, facts):
    """Whether the host stuck to what the family told us. Made-up family stories are worse than no story."""
    invented = sarvam("/v2/systemone", json={
        "model": "sarvam-prism", "state": {"known facts": facts, "host said": line},
        "questions": {"invented": {"type": "noul", "instructions":
                                   "Does the host claim something about the family, a person or the photo that is not in the known facts?",
                                   "criteria": {"true": "It states an event, person, relation, object or habit the facts don't mention",
                                                "false": "It only uses the known facts, or is just praise, a reaction or a joke about the guess"}}},
    })["answers"]["invented"]["noul"]
    return invented < 0.5


def host_line(memory, order, lang):
    """The game master tells the host what to do, privately. The host says it in their own words."""
    for _ in range(3):
        line = chat(
            f"You are the warm host of a family quiz show. The game master has privately told you what to do. Do it in one or two short "
            f"spoken sentences in {lang['name']}, to the players. Never mention the game master, and never reveal the answer "
            "unless they told you to. Use only the facts given. No emoji. " + RESPECT
            + (" Write only in Devanagari." if lang["code"] == "hi-IN" else ""),
            json.dumps({"game master says": order, "facts about this photo": memory["facts"],
                        "question": memory["question"]["en"]["q"], "secret answer": memory["question"]["en"]["options"][0]},
                       ensure_ascii=False))
        if honest(line, memory["facts"] + [order]):
            return line
    raise ValueError("The host kept making things up. Try telling them exactly what to say.")


def ask_book(question):
    return chat("Answer the question from the family's memory book, in the language of the question, in at most two sentences. "
                "If the book doesn't say, say so. Never guess.",
                json.dumps({"memory book": memories.all_facts(), "question": question}, ensure_ascii=False), max_tokens=200)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "static"), **kwargs)

    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".wasm": "application/wasm"}

    def end_headers(self):
        self.send_header("Content-Security-Policy", ONLY_HERE)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def reply(self, body, content_type="application/json", status=200):
        if content_type == "application/json":
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self, body):
        # Other websites open in this browser must not be able to reach the family's photos.
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in HOSTS or (origin and urlparse(origin).netloc not in HOSTS):
            return self.reply({"error": "not allowed"}, status=403)
        url = urlparse(self.path)
        parts = url.path.split("/")[2:]
        query = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        try:
            result = getattr(self, f"{self.command.lower()}_{parts[0]}", None)
            if not result:
                return self.reply({"error": "not found"}, status=404)
            answer = result(parts[1:], query, body)
            if isinstance(answer, tuple):
                self.reply(*answer)
            else:
                self.reply(answer)
        except Exception as e:
            self.reply({"error": str(e) or type(e).__name__}, status=500)

    def do_GET(self):
        self.handle_api(b"") if self.path.startswith("/api/") else super().do_GET()

    def do_POST(self):
        self.handle_api(self.rfile.read(int(self.headers.get("Content-Length", 0))))

    do_DELETE = do_POST

    def words(self, body, code="unknown"):
        """What someone typed, or said."""
        content_type = self.headers.get("Content-Type", "")
        return body.decode() if content_type.startswith("text/plain") else listen(body, content_type.split(";")[0], code)

    # The game master's page

    def get_book(self, parts, query, body):
        return {"voice": bool(api_key()), "immich": bool(IMMICH), "memories": memories.load()}

    def get_photo(self, parts, query, body):
        return memories.path(parts[0]).read_bytes(), "image/jpeg"

    def get_mark(self, parts, query, body):
        return memories.path(parts[0], "png").read_bytes(), "image/png"

    def get_immich(self, parts, query, body):
        if parts:
            if not re.fullmatch(r"[0-9a-f-]{36}", parts[0]):
                raise ValueError("bad photo id")
            return immich.image(IMMICH, parts[0])
        return immich.some_photos(IMMICH)

    def post_photo(self, parts, query, body):
        return memories.add(body)

    def delete_photo(self, parts, query, body):
        memories.remove(parts[0])
        return {}

    def post_mark(self, parts, query, body):
        return memories.set_mark(parts[0], body)

    def post_hide(self, parts, query, body):
        return memories.set_hide(parts[0], json.loads(body))

    def post_tell(self, parts, query, body):
        said = self.words(body)
        if not said.strip():
            raise ValueError("Didn't catch that. Try again.")
        memory = memories.find(parts[0])
        memory = memories.update(parts[0], said=memory["said"] + [said])  # kept even if writing the question fails
        memory = memories.update(parts[0], **notes(memory))
        return memories.update(parts[0], question=draft(memory))

    def post_fresh(self, parts, query, body):
        memory = memories.find(parts[0])
        return memories.update(parts[0], question=draft(memory, other_than=memory["question"]))

    def post_question(self, parts, query, body):
        question = json.loads(body)
        check(question)
        return memories.update(parts[0], question={lang: {"q": question[lang]["q"], "options": question[lang]["options"]}
                                                   for lang in ("en", "hi")})

    def post_askbook(self, parts, query, body):
        said = self.words(body)
        return {"said": said, "text": ask_book(said)}

    def get_answer(self, parts, query, body):
        memory = memories.find(parts[0])
        return {"answer": memory["question"][query["lang"]]["options"][0], "facts": memory["facts"]}

    # The stage

    def get_game(self, parts, query, body):
        return {"voice": bool(api_key()),
                "photos": [{"id": m["id"], "mark": m["mark"], "hide": m.get("hide", []), "credit": m.get("credit", "")} for m in memories.playable()]}

    def post_ask(self, parts, query, body):
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        q = memory["question"][query["lang"]]["q"]
        options, _ = memories.shuffled(memory, query["lang"], query["game"])
        text = lang["ask"].format(player=query["player"], amount=query["amount"], q=q)
        return {"q": q, "options": options, "text": text,
                "audio": speak(text + " " + " ".join(f"{k}: {v}." for k, v in options.items()), lang)}

    def post_hear(self, parts, query, body):
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        started = time.monotonic()
        said = self.words(body, lang["code"])
        heard = time.monotonic()
        if not said.strip():
            return {"said": "", "move": "nothing"}
        options, _ = memories.shuffled(memory, query["lang"], query["game"])
        options = {k: v for k, v in options.items() if k not in query.get("gone", "")}
        move = understand(said, options, query["stage"])
        return {"said": said, "move": move,
                "times": {"listen": round(heard - started, 2), "understand": round(time.monotonic() - heard, 2)}}

    def post_line(self, parts, query, body):
        """One of the host's fixed lines, such as "Shall I lock it?"."""
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        options, _ = memories.shuffled(memory, query["lang"], query["game"])
        pick = query.get("pick", "")
        text = lang[query["line"]].format(pick=pick, option=options.get(pick, ""), amount=query.get("amount", ""))
        return {"text": text, "audio": speak(text, lang)}

    def post_fifty(self, parts, query, body):
        memory = memories.find(parts[0])
        _, right = memories.shuffled(memory, query["lang"], query["game"])
        wrong = [k for k in "ABCD" if k != right]
        return {"gone": wrong[:2] if ord(query["game"][-1]) % 2 else wrong[1:]}

    def post_lock(self, parts, query, body):
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        options, answer = memories.shuffled(memory, query["lang"], query["game"])
        right = query["pick"] == answer or "accept" in query  # the game master can overrule the host
        text = lang["right" if right else "wrong"].format(pick=answer, option=options[answer])
        text = f"{text} {remark(memory, query['player'], options.get(query['pick'], ''), right, lang)}".strip()
        return {"right": right, "answer": query["pick"] if "accept" in query and query["pick"] else answer,
                "text": text, "audio": speak(text, lang)}

    def post_host(self, parts, query, body):
        lang = LANGUAGES[query["lang"]]
        text = host_line(memories.find(parts[0]), body.decode(), lang)
        return {"text": text, "audio": speak(text, lang)}

    def post_words(self, parts, query, body):
        return {"said": self.words(body)}


if __name__ == "__main__":
    if "--immich-demo" in sys.argv:
        IMMICH = immich.demo()
    elif setting("IMMICH_HELPER"):
        IMMICH = immich.with_helper(setting("IMMICH_HELPER"))
    elif setting("IMMICH_URL"):
        IMMICH = immich.with_key(setting("IMMICH_URL"), setting("IMMICH_API_KEY"))
    print("Game master: http://localhost:8000/studio.html")
    print("Stage:       http://localhost:8000")
    print("Voice is " + ("on" if api_key() else "OFF: add SARVAM_API_KEY to .env"))
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
