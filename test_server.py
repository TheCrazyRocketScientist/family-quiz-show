import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import memories
import server

OPTIONS = {"A": "Goa", "B": "Kerala", "C": "Mussoorie", "D": "Shimla"}
QUESTION = {"en": {"q": "Where?", "options": ["Goa", "Kerala", "Mussoorie", "Shimla"]},
            "hi": {"q": "कहाँ?", "options": ["गोवा", "केरल", "मसूरी", "शिमला"]}}


class Game(unittest.TestCase):
    def understand(self, said, stage="pick", choice=None, sure=0.9):
        reply = {"answers": {"move": {"choice": choice, "probabilities": {choice: sure}}}}
        with patch("server.api_key", return_value="test"), patch("server.sarvam", return_value=reply) as call:
            return server.understand(said, OPTIONS, stage), call

    def test_plain_answers_need_no_model(self):
        for said, move in [("B", "B"), ("option c.", "C"), ("Goa!", "A")]:
            got, call = self.understand(said)
            self.assertEqual(got, move)
            call.assert_not_called()

    def test_asks_again_when_unsure(self):
        self.assertEqual(self.understand("not Goa, Shimla", choice="D", sure=0.4)[0], "unsure")
        self.assertEqual(self.understand("the last one", choice="D")[0], "D")

    def test_yes_and_no_only_count_when_locking(self):
        for stage, there in [("pick", False), ("lock", True)]:
            _, call = self.understand("haan", stage, choice="unsure")
            self.assertEqual("yes" in call.call_args[1]["json"]["questions"]["move"]["criteria"], there)

    def test_options_are_shuffled_the_same_way_all_game_and_in_both_languages(self):
        memory, seen = {"id": "a", "question": QUESTION}, set()
        for game in map(str, range(40)):
            en, right = memories.shuffled(memory, "en", game)
            hi, right_hi = memories.shuffled(memory, "hi", game)
            self.assertEqual((en[right], hi[right_hi], right), ("Goa", "गोवा", right_hi))
            self.assertEqual(memories.shuffled(memory, "en", game)[0], en)
            seen.add(right)
        self.assertEqual(seen, set("ABCD"))

    def test_fifty_never_removes_the_right_answer(self):
        with patch("memories.find", return_value={"id": "a", "question": QUESTION}):
            for game in map(str, range(20)):
                gone = server.Handler.post_fifty(None, ["a"], {"lang": "en", "game": game}, b"")["gone"]
                self.assertEqual(len(set(gone)), 2)
                self.assertNotIn(memories.shuffled({"id": "a", "question": QUESTION}, "en", game)[1], gone)

    def test_fastest_right_answer_wins(self):
        for heard, out, player, wrong in [
            ([("Asha", "B"), ("Ravi", "A"), ("Meera", "A")], [], "Ravi", ["Asha"]),
            ([("Asha", "B"), ("Asha", "A")], [], None, ["Asha"]),  # no second guesses
            ([("Asha", "A"), ("Ravi", "A")], ["Asha"], "Ravi", []),
            ([("Asha", None)], [], None, []),
        ]:
            got = server.fastest(heard, "A", out)
            self.assertEqual((got["player"], [w["player"] for w in got["wrong"]]), (player, wrong))
        self.assertTrue(server.fastest([(None, "A")], "A", [])["right"])

    def test_a_guessed_name_does_not_win(self):
        for name, player in [("Asha", "Asha"), ("", None), ("Ravi", None), ("Goa", None)]:
            reply = {"heard": [{"name_said": name, "player": "Asha", "answer": "Goa"}]}
            with patch("server.as_json", return_value=reply), patch("server.sarvam", return_value={"answers": {"Asha": {"noul": 0.1}}}), \
                    patch("server.understand", return_value="A"):
                self.assertEqual(server.shouted("Asha, Goa!", OPTIONS, ["Asha", "Ravi"]), [(player, "A")])

    def test_game_master_can_overrule(self):
        query = {"lang": "en", "game": "1", "player": "Asha", "pick": "X"}
        with patch("memories.find", return_value={"id": "a", "question": QUESTION}), patch("server.api_key", return_value=None):
            self.assertFalse(server.Handler.post_lock(None, ["a"], query, b"")["right"])
            self.assertTrue(server.Handler.post_lock(None, ["a"], {**query, "accept": "1"}, b"")["right"])


class Book(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in [("FAMILY", Path(folder.name)), ("BOOK", Path(folder.name) / "book.json")]:
            patch.object(memories, name, value).start()
        self.addCleanup(patch.stopall)

    def test_facts_are_kept_for_later_games(self):
        one, two = memories.add(b"\xff\xd8\xff1"), memories.add(b"\xff\xd8\xff2")
        memories.update(one["id"], facts=["Asha burned the kheer."])
        self.assertEqual(memories.all_facts(besides=two["id"]), ["Asha burned the kheer."])
        self.assertEqual(memories.all_facts(besides=one["id"]), [])

    def test_removing_a_photo_deletes_its_files(self):
        photo = memories.add(b"\xff\xd8\xff")
        memories.set_mark(photo["id"], b"png")
        memories.remove(photo["id"])
        self.assertEqual([p.name for p in memories.FAMILY.iterdir()], ["book.json"])

    def test_demo_is_used_until_the_family_has_questions(self):
        self.assertEqual(memories.playable()[0]["id"], "varanasi")
        photo = memories.add(b"\xff\xd8\xff")
        self.assertEqual(memories.playable()[0]["id"], "varanasi")
        memories.update(photo["id"], question=QUESTION)
        self.assertEqual([m["id"] for m in memories.playable()], [photo["id"]])

    def test_hidden_areas_reach_the_stage(self):
        photo = memories.add(b"\xff\xd8\xff")
        memories.update(photo["id"], question=QUESTION)
        memories.set_hide(photo["id"], [[0.1, 0.2, 0.3, 0.4]])
        self.assertEqual(server.Handler.get_game(None, [], {}, b"")["photos"][0]["hide"], [[0.1, 0.2, 0.3, 0.4]])
        with self.assertRaises(ValueError):
            memories.set_hide(photo["id"], [[0.1, 0.2, 0, 0.4]])

    def test_the_host_knows_whose_story_it_is(self):
        self.assertEqual(server.story({"said": ["I fell."]}), "I fell.")
        memories.set_teller(" Asha ", "her")
        self.assertEqual(server.story({"said": ["I fell."]}), "Asha says: I fell.")
        self.assertIn("Asha spilled juice on her dad", server.outsider())
        for line, clumsy in [("Asha spilled juice on her dad!", False), ("Asha spilled juice on Asha's dad!", True), ("Asha rode with Mom", True),
                             ("Asha rode with her mom and dad", False)]:
            self.assertEqual(server.clumsy(line), clumsy, line)

    def test_photo_ids_cannot_reach_other_files(self):
        with self.assertRaises(ValueError):
            memories.path("../.env")

    def test_the_story_survives_a_failed_question(self):
        photo = memories.add(b"\xff\xd8\xff")
        handler = type("H", (), {"words": lambda self, body: "Goa, 2015"})()
        with patch("server.draft", side_effect=RuntimeError("down")), self.assertRaises(RuntimeError):
            server.Handler.post_tell(handler, [photo["id"]], {}, b"")
        self.assertEqual(memories.find(photo["id"])["said"], ["Goa, 2015"])


class Questions(unittest.TestCase):
    def test_waits_when_sarvam_is_busy(self):
        busy, fine = Mock(status_code=429, ok=False), Mock(status_code=200, ok=True, json=lambda: {"done": 1})
        with patch("server.api_key", return_value="test"), patch("server.time.sleep") as sleep:
            with patch("server.requests.post", side_effect=[busy, busy, fine]):
                self.assertEqual(server.sarvam("/x"), {"done": 1})
            self.assertEqual(sleep.call_count, 2)
            with patch("server.requests.post", return_value=busy), self.assertRaisesRegex(RuntimeError, "busy"):
                server.sarvam("/x")

    def test_demo_questions_are_valid(self):
        for memory in json.loads((server.ROOT / "photos.json").read_text()):
            server.check(memory["question"])

    def test_invented_or_rude_answers_and_mixed_scripts_are_rejected(self):
        memory = {"said": ["Goa trip"]}
        for stated, misfit, rude, good in [(0.97, 0.03, 0.04, True), (0.57, 0.03, 0.04, False), (0.97, 0.96, 0.04, False), (0.97, 0.03, 0.6, False)]:
            with patch("server.sarvam", return_value={"answers": {
                    "stated": {"noul": stated}, "misfit": {"noul": misfit}, "rude": {"noul": rude}, "odd": {"noul": 0.1}, "differs": {"noul": 0.1}}}):
                self.assertEqual(server.sound(memory, QUESTION, None), good)
        mixed = {**QUESTION, "hi": {"q": "रिunion कहाँ?", "options": QUESTION["hi"]["options"]}}
        self.assertFalse(server.sound(memory, mixed, None))

    def test_host_never_speaks_as_family(self):
        for line in ["I love that this is our first ride", "We went to Goa", "यह हमारी पहली यात्रा थी", "मैं और पापा"]:
            self.assertTrue(server.FIRST_PERSON.search(line), line)
        for line in ["The family rode a bus in India", "Their mom loved Mumbai", "उनकी माँ हमेशा हँसती थीं", "मैसूर में परिवार"]:
            self.assertFalse(server.FIRST_PERSON.search(line), line)

    def test_jokes_are_one_short_sentence_in_one_language(self):
        en, hi = server.LANGUAGES["en"], server.LANGUAGES["hi"]
        for line, lang, good in [("Asha, Ravi spilled the juice!", en, True), ("आशा, रवि ने जूस गिराया!", hi, True), ("आशा, Ravi ने जूस गिराया!", hi, False),
                                 ("Asha, वाह!", en, False), ("One. Two. Three.", en, False), ("word " * 30, en, False)]:
            self.assertEqual(server.clean(line, lang), good, line)

    def test_hints_never_contain_the_answer(self):
        memory = {"facts": ["They went to Goa."], "question": QUESTION}
        with patch("server.honest", return_value=True), patch("server.chat", side_effect=["It was Goa!", "वह गोवा था", "Think of beaches."]):
            self.assertEqual(server.host_line(memory, "give a hint", server.LANGUAGES["en"]), "Think of beaches.")

    def test_swapped_relatives_are_noticed(self):
        for hindi, same in [("नाना जी का घर", True), ("नानी जी का घर", False), ("माउसा जी", False)]:
            question = {"en": {"options": ["Nana ji's house", "Goa"]}, "hi": {"options": [hindi, "गोवा"]}}
            self.assertEqual(server.same_relatives(question), same)

    def test_repeated_options_are_rejected(self):
        with self.assertRaises(ValueError):
            server.check({**QUESTION, "en": {"q": "Where?", "options": ["Goa", "goa", "Kerala", "Shimla"]}})


if __name__ == "__main__":
    unittest.main()
