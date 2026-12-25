"""Family Quiz Show server. Keeps your keys and your family's photos on this computer.

python3 server.py                 offers photos from your Immich library if it is set in .env
python3 server.py --immich-demo   offers photos from Immich's public demo server
"""
import json
import os
import random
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
        "race_ask": "यह सवाल सबके लिए है. पहले अपना नाम बोलिए, फिर जवाब. {q}",
        "race_wrong": "नहीं, {option} नहीं. कोई और?",
        "race_who": "सही जवाब! पर यह बोला किसने? अपना नाम बताइए.",
        "race_unsure": "समझ नहीं आया. पहले अपना नाम बोलिए, फिर जवाब.",
        "race_end": "खेल ख़त्म! जीत हुई है {player} की. सबने बहुत अच्छा खेला!",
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
        "race_ask": "This one is for everyone. Say your name, then your answer. {q}",
        "race_wrong": "No, not {option}. Anyone else?",
        "race_who": "That's right! But who said it? Tell me your name.",
        "race_unsure": "I didn't get that. Say your name, then your answer.",
        "race_end": "And that's the game! The winner is {player}. Well played, everyone!",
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
    for wait in (1, 2, 4, 8, 0):
        r = requests.post(SARVAM + path, headers={"api-subscription-key": api_key()}, timeout=30, **kwargs)
        if r.status_code != 429 or not wait:
            break
        time.sleep(wait)  # too many requests at once
    if r.status_code == 429:
        raise RuntimeError("Sarvam is busy. Wait a minute, then try again.")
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
    name, their = memories.teller().values()
    return as_json("Someone describes a family photo. Return:\n"
                   "facts: what they said, split into short standalone English sentences with names. Add nothing: never list a person, "
                   "place or feeling they did not mention. Keep their own word for a relative, so नानी stays Nani, not grandma. "
                   + (f"Write I and me as {name}, and my as {their}. " if name else "Write I and we as the family. ") +
                   "\npeople: the names of the people they actually mentioned, in English letters. Nobody else.",
                   story(memory), "notes", NOTES)


RESPECT = ("Real family members, including elders, are listening. Be warm and respectful to all of them: call them exactly what the family calls them, "
           "and never insult a person, mock their looks or age, or put them next to an animal or an object. ")


def outsider():
    """Keeps the host from talking as if it were in the family."""
    name, their = memories.teller().values()
    return ((f"{name} told these stories, so I and me in them mean {name}. Name {name} once, then say {their}: \"I spilled juice on Dad\" "
             f"becomes \"{name} spilled juice on {their} dad\". Always say {their} mom and {their} dad, never just Mom or Dad "
             "(in Hindi: उनकी मम्मी, उनके पापा). " if name else
             "In these stories, I and we mean the family. ")
            + "You are an outsider who was never there, so never say I, we or our. ")


def clumsy(line):
    """Repeats the storyteller's name, or says Mom or Dad as if they were the host's own."""
    name = memories.teller()["name"]
    return bool(name and line.lower().count(name.lower()) > 1
                or re.search(r"(?<!his )(?<!her )(?<!their )(?<!your )(?<!'s )(?<!and )\b(mom|dad|mummy|papa)\b", line, re.I))


def story(memory):
    name = memories.teller()["name"]
    return (f"{name} says: " if name else "") + " ".join(memory["said"])


FIRST_PERSON = re.compile(r"\b(i|me|my|mine|we|us|our|ours)\b|(?<![\u0900-\u097f])(मैं|मैंने|मुझे|मेर[ाीे]|हम|हमने|हमें|हमार[ाीे])(?![\u0900-\u097f])", re.I)


def draft(memory, other_than=None):
    """A question in both languages, from what the game master said about a photo."""
    # Only names from other photos: given their stories too, it stitches them into nonsense answers.
    told = {"game master said": story(memory), "names in this family": memories.people()}
    if other_than:
        told["already asked"] = {"question": other_than["en"]["q"], "answer": other_than["en"]["options"][0]}
    for _ in range(5):
        question = as_json(
            "You prepare a family quiz about one photo, from what the game master said about it. Return:\n"
            "en: one multiple-choice question about the photo, in English, with 4 options of at most 5 words each. "
            "The FIRST option is the correct answer and must come from what they said. The other three are wrong but believable: "
            "ordinary, real things that someone looking at this photo might guess, as specific as the correct answer and worded the same way. "
            "If the answer is a zoo, they are other zoos. Each option must be a natural answer if said on its own. "
            "All four must be the same kind of answer: four people for who, four places for where, four things for what, four reasons "
            "for why. For who, use other people from this family, then relations such as Chacha ji or Bua ji. If the true answer to a who "
            "question is not a person, ask something else. Never say highlighted, circled or marked. "
            + outsider() + RESPECT + "If they dictated a question, use it. Never give the answer away in the question. "
            + ("Ask about a DIFFERENT fact from the one already asked, so the correct answer is different too.\n"
               if other_than else "Prefer the detail the family will most enjoy remembering.\n") +
            "hi: exactly the same question and options in the same order, in natural spoken Hindi. Write every word in Devanagari, "
            "including names and English words. Translate small words such as in, the and at. Spell relations correctly: मौसा जी, मौसी जी, मामा जी, चाचा जी, बुआ जी, नानी जी.",
            json.dumps(told, ensure_ascii=False), "quiz", DRAFT)
        if sound(memory, question, other_than):
            return question
    raise ValueError("Saved the story, but couldn't make a good question from it. Tell me a bit more about this photo.")


ODD = 0.8  # measured: nonsense scored 0.96 or more, sensible answers 0.6 or less


RELATIONS = {"nana": "नाना", "nani": "नानी", "dada": "दादा", "dadi": "दादी", "mama": "मामा", "mami": "मामी", "mausa": "मौसा", "mausi": "मौसी",
             "chacha": "चाचा", "chachi": "चाची", "bua": "बुआ", "phupha": "फूफा", "tau": "ताऊ", "tai": "ताई"}


def same_relatives(question):
    """Whether the Hindi answers name the same relatives as the English ones. The model sometimes swaps them."""
    return all(hindi in hi for en, hi in zip(question["en"]["options"], question["hi"]["options"])
               for word, hindi in RELATIONS.items() if re.search(rf"\b{word}\b", en.lower()))


def sound(memory, question, other_than):
    """Whether a drafted question is fit to ask. The model that writes them invents answers now and then."""
    try:
        check(question)
    except ValueError:
        return False
    # English letters inside Hindi words, which the host then can't say.
    if re.search("[A-Za-z]", question["hi"]["q"] + "".join(question["hi"]["options"])):
        return False
    if re.search("[\u0900-\u097f]", question["en"]["q"] + "".join(question["en"]["options"])) or not same_relatives(question):
        return False
    if any(FIRST_PERSON.search(text) for lang in ("en", "hi") for text in [question[lang]["q"], *question[lang]["options"]]):
        return False
    if clumsy(question["en"]["q"]):
        return False
    if any(re.match("(इन|द|एट|ए) ", option) for option in question["hi"]["options"]):  # "in", "the" and "at", only spelled out
        return False
    q, (right, *wrong) = question["en"]["q"], question["en"]["options"]
    tests = {
        "stated": f'Does the story clearly say that the answer to "{q}" is "{right}"?',
        "misfit": "Does any of the four answers fail to fit the question grammatically, such as an event or a date offered "
                  "for a who question?",
        "odd": "Is any of the four answers strange or clumsy as a reply to the question, such as a train or an animal offered for a where "
               "question, or words that don't belong together?",
        "rude": "Would any answer embarrass or insult a family elder, such as an animal or an object offered next to a person's name, "
                "or a joke about someone's looks or age?",
    }
    pairs = [f"{en} = {hi}" for en, hi in zip(question["en"]["options"], question["hi"]["options"])]
    tests["differs"] = "Does any pair in translations name a different person, place or thing in Hindi than in English, such as Nana ji = नानी जी?"
    answers = sarvam("/v2/systemone", json={
        "model": "sarvam-prism", "state": {"story": story(memory), "question": q, "answers": [right, *wrong], "translations": pairs},
        "questions": {k: {"type": "noul", "instructions": t} for k, t in tests.items()},
    })["answers"]
    if other_than and right.lower() == other_than["en"]["options"][0].lower():
        return False
    # Measured on 17 good and bad examples: good ones scored 0.95 or more, and 0.04 or less.
    return answers["stated"]["noul"] > 0.9 and answers["misfit"]["noul"] < 0.5 and answers["rude"]["noul"] < 0.3 and answers["odd"]["noul"] < ODD \
        and answers["differs"]["noul"] < 0.5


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


def shouted(said, options, players):
    """Who answered what, in the order they spoke, when everyone answers at once: [(player or None, letter or None)]."""
    # It gives back the answer's words, not its letter: asked for letters, it sometimes just counts A, B, C.
    entry = {"type": "object", "required": ["name_said", "player", "answer"], "additionalProperties": False, "properties": {
        "name_said": {"type": "string"},
        "player": {"type": "string", "enum": [*players, "unknown"]},
        "answer": {"type": "string", "enum": [*options.values(), "none"]}}}
    heard = as_json("Several players of a quiz answered out loud, maybe at the same time. From the transcript, list each answer in the "
                    "order it was spoken, with the player whose name goes with it. Players say their own name first. When two names come "
                    "together and then two answers, the first name goes with the first answer. Names and answers may be in any language "
                    "or script, and an answer may be a letter or a position. name_said: the player's name copied exactly from the "
                    "transcript, or empty if they said none. Use unknown if no name was said, and none if no answer was.",
                    json.dumps({"players": players, "answers": options, "transcript": said}, ensure_ascii=False), "shouted",
                    {"type": "object", "required": ["heard"], "additionalProperties": False,
                     "properties": {"heard": {"type": "array", "items": entry}}})["heard"]
    letters = {option: letter for letter, option in options.items()}
    # Without a name it tends to guess one, so the name has to really be in what was said.
    guesses = {h["player"] for h in heard if h["player"] != "unknown" and not (
        h["name_said"].strip() and h["name_said"] in said and h["name_said"] not in letters)}
    if guesses:  # or a real name, written in another script than the player list
        sure = sarvam("/v2/systemone", json={"model": "sarvam-prism", "state": {"transcript": said}, "questions": {
            name: {"type": "noul", "instructions": f'Is the name "{name}" said in the transcript, in any script or spelling?'} for name in guesses}})["answers"]
        guesses = {name for name in guesses if sure[name]["noul"] < 0.2}  # measured: 0.43 or more if said, 0.03 or less if not
    named = [(h["player"], letters.get(h["answer"])) for h in heard if h["player"] not in guesses | {"unknown"}]
    if named:
        return named
    move = understand(said, options, "pick")  # it also makes up extra answers when nobody gave a name
    return [(None, move)] if move in options else []


def fastest(heard, right, out):
    """Goes through what was heard until someone is right. Only a player's first answer counts."""
    wrong, out = [], set(out)
    for player, letter in heard:
        if not letter or player in out:
            continue
        if letter == right:
            return {"right": True, "player": player, "pick": letter, "wrong": wrong}
        wrong.append({"player": player, "pick": letter})
        if player:
            out.add(player)
    return {"right": False, "player": None, "pick": None, "wrong": wrong}


def remark(memory, player, option, right, lang):
    """One line from the host after the answer, using what the family has told us."""
    if not api_key():
        return ""
    facts, older = memory["facts"], memories.facts_about(memory["people"], besides=memory["id"])
    if older and random.random() < 0.3:  # one or the other: given both, it joins them into one story that never happened
        facts = older
    ask = (
        f"You host a family quiz show. {player} just {'got a question right' if right else 'guessed wrong'}. Say one short, warm, "
        f"{'delighted' if right else 'gently teasing'} sentence to {player} in {lang['name']}, at most 18 words, that mentions one thing "
        "from what happened. Only use what is given. Don't say whether the answer was right. No emoji. " + outsider() + RESPECT
        + (f"{player} is the storyteller, so say you and your dad, not his or her. " if player == memories.teller()["name"] else "")
        + ("Write everything in Devanagari, names too, and use आप." if lang["code"] == "hi-IN" else ""))
    told = json.dumps({"what happened": facts, "they answered": option}, ensure_ascii=False)
    for _ in range(2):  # then rather no joke than a bad one
        line = chat(ask, told)
        if clean(line, lang) and honest(line, facts):
            return line
    return ""


def clean(line, lang):
    """One short sentence, all in one language, from someone outside the family."""
    other = "[A-Za-z]" if lang["code"] == "hi-IN" else "[\u0900-\u097f]"
    return (len(line.split()) <= 26 and len(re.findall(r"[.!?।]+(?=\s|$)", line)) <= 2
            and not re.search(other, line) and not FIRST_PERSON.search(line) and not clumsy(line))


def honest(line, facts):
    """Whether the host stuck to what the family told us. Made-up family stories are worse than no story."""
    invented = sarvam("/v2/systemone", json={
        "model": "sarvam-prism", "state": {"known facts": facts, "I and my in the facts means": memories.teller()["name"] or "someone in the family",
                                           "host said": line},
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
            "unless they told you to. Use only the facts given. No emoji. " + outsider() + RESPECT
            + (" Write only in Devanagari." if lang["code"] == "hi-IN" else ""),
            json.dumps({"game master says": order, "facts about this photo": memory["facts"],
                        "question": memory["question"]["en"]["q"], "secret answer": memory["question"]["en"]["options"][0]},
                       ensure_ascii=False))
        leaked = any(a.lower() in line.lower() and a.lower() not in order.lower()
                     for a in (memory["question"][code]["options"][0] for code in ("en", "hi")))
        if not leaked and not FIRST_PERSON.search(line) and honest(line, memory["facts"] + [order]):
            return line
    raise ValueError("The host couldn't say that well without giving something away. Try telling them exactly what to say.")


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
        return {"voice": bool(api_key()), "immich": bool(IMMICH), "teller": memories.teller(), "memories": memories.load()}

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

    def post_teller(self, parts, query, body):
        memories.set_teller(**json.loads(body))
        return {}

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
        if not memory["facts"]:  # something failed while the story was being saved
            memory = memories.update(parts[0], **notes(memory))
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

    def get_right(self, parts, query, body):
        return {"right": memories.shuffled(memories.find(parts[0]), query["lang"], query["game"])[1]}

    def post_ask(self, parts, query, body):
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        q = memory["question"][query["lang"]]["q"]
        options, _ = memories.shuffled(memory, query["lang"], query["game"])
        text = lang["race_ask" if "race" in query else "ask"].format(player=query["player"], amount=query["amount"], q=q)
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

    def post_race(self, parts, query, body):
        """Everyone answers at once. With `who`, only finds out whose voice it was."""
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        said, players = self.words(body), json.loads(query["players"])
        options, answer = memories.shuffled(memory, query["lang"], query["game"])
        options = {k: v for k, v in options.items() if k not in query.get("gone", "")}
        heard = shouted(said, options, players) if said.strip() else []
        if "who" in query:
            return {"said": said, "player": next((player for player, _ in heard if player), None)}
        return {"said": said, **fastest(heard, answer, json.loads(query["out"]))}

    def post_line(self, parts, query, body):
        """One of the host's fixed lines, such as "Shall I lock it?"."""
        memory, lang = memories.find(parts[0]), LANGUAGES[query["lang"]]
        options, _ = memories.shuffled(memory, query["lang"], query["game"])
        pick = query.get("pick", "")
        text = lang[query["line"]].format(pick=pick, option=options.get(pick, ""), amount=query.get("amount", ""),
                                          player=query["player"])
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
        if "race" in query and right:
            text = f"{query['player']}! {text}"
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
