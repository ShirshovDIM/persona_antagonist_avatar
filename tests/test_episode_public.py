"""The r10 scene through a fake Bot API; no PyYAML, rendering, files or keys."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from avatar.telegram_episode import (
    ACTION, CONTACT, LAMP, LAMP_DELAY, PANEL_COMPLETE, PANEL_CONTACT, PanelEpisode,
    PanelObserver,
)


class FakeBotAPI:
    def __init__(self, now):
        self.now = now
        self.events = []

    def call(self, method, payload, *, timeout=None):
        self.events.append((method, payload, self.now()))
        return {"message_id": 56}

    def upload(self, method, field, media, mime, payload):
        self.events.append((method, {"video": media.name, "field": field}, self.now()))


class ClosedScene(unittest.TestCase):
    def test_inline_button_changes_take_only_after_both_observations(self):
        self.now = 0.0
        api = FakeBotAPI(lambda: self.now)
        stage = SimpleNamespace(
            stocks={mode: Path(mode + ".mp4") for mode in ("cold", "proof")},
            lines={"cold": {"text": "Я слушаю."}, "proof": {"text": "Сначала щелчок. Потом свет."}},
        )
        episode = PanelEpisode(api, stage, RuntimeError, clock=lambda: self.now, sleep=self.sleep)
        self.assertTrue(episode.start(32))
        self.assertEqual(api.events[0][1]["video"], "cold.mp4")
        button = api.events[1][1]["reply_markup"]["inline_keyboard"][0][0]
        self.assertEqual(set(button), {"text", "callback_data"})
        self.assertEqual(button["text"], ACTION)
        query = {"id": "synthetic", "data": button["callback_data"],
                 "message": {"message_id": 56, "chat": {"id": 32, "type": "private"}},
                 "from": {"id": 32, "is_bot": False}}
        self.assertTrue(episode.callback(32, query))
        self.assertEqual([method for method, _, _ in api.events], [
            "sendVideoNote", "sendMessage", "answerCallbackQuery", "editMessageText",
            "editMessageText", "sendVideoNote",
        ])
        self.assertEqual(api.events[3][1]["text"], PANEL_CONTACT)
        self.assertEqual(api.events[4][1]["text"], PANEL_COMPLETE)
        self.assertGreaterEqual(api.events[4][2] - api.events[3][2], LAMP_DELAY)
        self.assertEqual(api.events[5][1]["video"], "proof.mp4")
        self.assertFalse(episode.callback(32, query))
        self.assertEqual([method for method, _, _ in api.events].count("sendVideoNote"), 2)

    def sleep(self, seconds):
        self.now += seconds

    def test_click_and_lamp_without_contact_are_not_evidence(self):
        actor = PanelObserver()
        self.assertFalse(actor.observe("player.switch", 0))
        self.assertFalse(actor.observe(LAMP, 1))
        self.assertFalse(actor.observe(CONTACT, 2))
        self.assertEqual(actor.mode, "cold")
