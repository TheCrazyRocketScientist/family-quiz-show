import unittest
from unittest.mock import patch

import server

YEAR = {"ask": "year", "year": 2018}
PLACE = {"ask": "place", "place": "Varanasi"}


class Judge(unittest.TestCase):
    def setUp(self):
        patch("server.api_key", return_value="test").start()
        self.addCleanup(patch.stopall)

    def test_year_scoring_without_calling_the_model(self):
        with patch("server.sarvam", side_effect=AssertionError("should not be called")):
            for said, verdict in [("2018", "right"), ("शायद 2018 में", "right"), ("2019", "close"), ("2017?", "close"),
                                  ("2010", "wrong")]:
                self.assertEqual(server.judge(YEAR, said), verdict, said)
            self.assertEqual(server.judge(PLACE, "Varanasi!"), "right")

    def test_changed_mind_asks_the_model(self):
        with patch("server.chat", return_value='{"year": 2018}') as chat:
            self.assertEqual(server.judge(YEAR, "2016... no, 2018"), "right")
            chat.assert_called_once()
        with patch("server.chat", return_value='{"year": null}'):
            self.assertEqual(server.judge(YEAR, "no idea"), "wrong")

    def test_place_uses_prism_probability(self):
        for said, p, verdict in [("Banaras", 0.9, "right"), ("Not Varanasi, Hampi", 0.2, "wrong")]:
            with patch("server.sarvam", return_value={"answers": {"same": {"noul": p}}}):
                self.assertEqual(server.judge(PLACE, said), verdict)

    def test_right_state_but_wrong_town_is_close(self):
        goa = {"ask": "place", "place": "Calangute, Goa, India", "state": "Goa"}
        for state, verdict in [(0.9, "close"), (0.1, "wrong")]:
            with patch("server.sarvam", return_value={"answers": {"same": {"noul": 0.1}, "state": {"noul": state}}}):
                self.assertEqual(server.judge(goa, "somewhere"), verdict)
        with patch("server.api_key", return_value=None):
            self.assertEqual(server.judge(goa, "goa"), "close")
            self.assertEqual(server.judge(goa, "Kerala"), "wrong")

    def test_host_always_states_the_scored_result(self):
        en = server.LANGUAGES["en"]
        with patch("server.chat", return_value="What a memory!"):
            self.assertEqual(server.reaction(YEAR, "Asha", "2018", "right", en),
                             "That's right! The answer is 2018. What a memory!")
        with patch("server.chat", return_value="It was 2012!"):
            self.assertEqual(server.reaction(YEAR, "Asha", "2010", "wrong", en), "No! The answer is 2018.")


class ImmichQuestions(unittest.TestCase):
    def ask(self, exif=None, people=()):
        return server.immich.to_question(
            {"id": "a", "localDateTime": "2019-05-01T00:00:00.000Z", "exifInfo": exif, "people": list(people)})

    def test_uses_only_what_immich_knows(self):
        self.assertIsNone(self.ask())
        self.assertIsNone(self.ask({"dateTimeOriginal": "2019-05-01"}), "no camera details, so don't trust the date")
        self.assertEqual(self.ask({"dateTimeOriginal": "2019-05-01", "make": "Canon"})["year"], 2019)
        self.assertEqual(self.ask({"city": "Hampi", "country": "India"})["place"], "Hampi, India")

    def test_never_asks_about_the_home_city(self):
        def photos(*cities):
            return [{"id": "a", "exifInfo": {"city": c}} for c in cities]
        self.assertEqual(server.immich.home_city(photos("Home", "Home", "Goa", "Hampi")), "Home")
        self.assertIsNone(server.immich.home_city(photos("Agra", "Goa", "Hampi")))
        self.assertIsNone(server.immich.home_city([]))
        self.assertIsNone(server.immich.to_question(photos("Home")[0], "Home"))

    def test_years_do_not_crowd_out_other_questions(self):
        mix = server.immich.balance([{"ask": "year"}] * 90 + [{"ask": "place"}] * 30)
        self.assertEqual([q["ask"] for q in mix].count("year"), 30)

    def test_asks_who_only_when_one_named_person_is_in_it(self):
        self.assertEqual(self.ask(people=[{"name": "Asha"}])["ask"], "who")
        self.assertIsNone(self.ask(people=[{"name": "Asha"}, {"name": ""}]))


if __name__ == "__main__":
    unittest.main()
