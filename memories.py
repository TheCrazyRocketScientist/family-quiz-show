"""The family's memory book: photos, what was said about them, and the questions made from that. Stays on this computer."""
import json
import random
import re
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).parent
FAMILY = ROOT / "family"  # never committed
BOOK = FAMILY / "book.json"
WRITING = threading.Lock()  # two photos can be described at once


def load():
    return json.loads(BOOK.read_text()) if BOOK.exists() else []


def save(book):
    FAMILY.mkdir(mode=0o700, exist_ok=True)
    draft = BOOK.with_suffix(".tmp")
    draft.write_text(json.dumps(book, ensure_ascii=False, indent=1))
    draft.replace(BOOK)  # so a crash can't leave half a book


def teller():
    """Whose words the stories are in, the I in "I spilled the juice", and whether to say his, her or their."""
    file = FAMILY / "teller.json"
    return json.loads(file.read_text()) if file.exists() else {"name": "", "their": "their"}


def set_teller(name, their="their"):
    if their not in ("his", "her", "their"):
        raise ValueError("Pick his, her or their.")
    FAMILY.mkdir(mode=0o700, exist_ok=True)
    (FAMILY / "teller.json").write_text(json.dumps({"name": name.strip()[:40], "their": their}, ensure_ascii=False))


def playable():
    """Memories with a question, or the demo ones if the family hasn't added any."""
    return [m for m in load() if m.get("question")] or json.loads((ROOT / "photos.json").read_text())


def find(memory_id):
    for m in load() + json.loads((ROOT / "photos.json").read_text()):
        if m["id"] == memory_id:
            return m
    raise KeyError(f"no photo {memory_id}")


def path(memory_id, kind="jpg"):
    """Where a photo (jpg) or its highlight (png) is kept."""
    if not re.fullmatch(r"[a-z0-9-]+", memory_id):
        raise ValueError("bad photo id")
    demo = ROOT / "photos" / f"{memory_id}.{kind}"
    return demo if demo.exists() else FAMILY / f"{memory_id}.{kind}"


def add(jpeg):
    if jpeg[:3] != b"\xff\xd8\xff":
        raise ValueError("not a JPEG photo")
    memory = {"id": uuid.uuid4().hex, "said": [], "facts": [], "people": [], "question": None, "mark": False, "hide": []}
    with WRITING:
        save(load() + [memory])
    path(memory["id"]).write_bytes(jpeg)
    return memory


def update(memory_id, **changes):
    with WRITING:
        book = load()
        memory = next(m for m in book if m["id"] == memory_id)
        memory.update(changes)
        save(book)
    return memory


def remove(memory_id):
    with WRITING:
        save([m for m in load() if m["id"] != memory_id])
    for kind in ("jpg", "png"):
        (FAMILY / f"{memory_id}.{kind}").unlink(missing_ok=True)


def set_mark(memory_id, png):
    if png:
        path(memory_id, "png").write_bytes(png)
    else:
        path(memory_id, "png").unlink(missing_ok=True)
    return update(memory_id, mark=bool(png))


def set_hide(memory_id, boxes):
    """Areas covered until the answer: [left, top, width, height], as fractions of the photo."""
    for x, y, w, h in boxes:
        if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1):
            raise ValueError("bad area to hide")
    return update(memory_id, hide=boxes)


def all_facts(besides=None):
    """Everything known from every photo, newest last."""
    return [fact for m in load() if m["id"] != besides for fact in m["facts"]]


def facts_about(names, besides=None):
    """The facts of one other photo that any of these people are in."""
    others = [m["facts"] for m in load() if m["id"] != besides and m["facts"] and set(m["people"]) & set(names)]
    return random.choice(others) if others else []


def people():
    """Everyone mentioned in any story."""
    return sorted({name for m in load() for name in m["people"]})


def shuffled(memory, lang, game):
    """The four options in this game's order, and the letter of the right one. The right one is stored first."""
    order = [0, 1, 2, 3]
    random.Random(game + memory["id"]).shuffle(order)
    options = memory["question"][lang]["options"]
    return dict(zip("ABCD", (options[i] for i in order))), "ABCD"[order.index(0)]
