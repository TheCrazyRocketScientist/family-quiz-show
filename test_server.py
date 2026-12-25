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
                                  ("2010", "wrong"), ("Varanasi, of course", "right")]:
                photo = PLACE if "Varanasi" in said else YEAR
                self.assertEqual(server.judge(photo, said), verdict, said)

    def test_changed_mind_asks_the_model(self):
        with patch("server.chat", return_value='{"year": 2018}') as chat:
            self.assertEqual(server.judge(YEAR, "2016... no, 2018"), "right")
            chat.assert_called_once()
        with patch("server.chat", return_value='{"year": null}'):
            self.assertEqual(server.judge(YEAR, "no idea"), "wrong")

    def test_place_uses_prism_probability(self):
        for p, verdict in [(0.9, "right"), (0.2, "wrong")]:
            with patch("server.sarvam", return_value={"answers": {"same": {"noul": p}}}):
                self.assertEqual(server.judge(PLACE, "Banaras"), verdict)

    def test_host_never_states_a_different_year(self):
        with patch("server.chat", return_value="Nope, it was 2012!"):
            line = server.reaction(YEAR, "Nani", "2010", "wrong", server.LANGUAGES["en"])
        self.assertEqual(line, "No! The answer is 2018.")


if __name__ == "__main__":
    unittest.main()
