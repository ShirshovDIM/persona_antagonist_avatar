import unittest

from avatar.lore_catalog import load_catalog
from avatar.world_followup import reply


class WorldFollowupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = load_catalog().world_cards()
        cls.facts = {c["id"]:c["fact"] for c in cls.cards}

    def test_linked_timeline_and_relevant_limit(self):
        previous = [("Зачем люди прилетели?", self.facts["alien_world"])]
        self.assertEqual(reply("А что было потом?", previous, self.cards), self.facts["fracture"])
        previous.append(("А что было потом?", self.facts["fracture"]))
        self.assertEqual(reply("За что они спорили?", previous, self.cards), self.facts["fracture"])
        self.assertIn("не знаю", reply("И что после этого?", previous, self.cards))
        self.assertIn("не знаю", reply("А в каком это было году?", previous, self.cards))
        self.assertEqual(reply("А до них тут кто-то жил?", previous, self.cards), self.facts["occupants"])
        previous.extend([("А в каком это было году?", "Точного года я не знаю."), ("Понятно.","Хорошо.")])
        self.assertEqual(reply("Что было до раскола?", previous, self.cards),self.facts["alien_world"])

    def test_does_not_bind_unrelated_subjects_player_stories_or_old_topics(self):
        world = ("Зачем люди прилетели?", self.facts["alien_world"])
        corridor = ("Я вошёл в лифт в 1981.", "Вы вошли в лифт.")
        self.assertIsNone(reply("А когда открыли лифт?", [world], self.cards))
        self.assertIsNone(reply("А что случилось потом?", [world, corridor], self.cards))
        self.assertIsNone(reply("А что было потом?", [(self.facts["alien_world"], "Понятно.")], self.cards))
        self.assertIsNone(reply("А что было потом?", [], self.cards))
