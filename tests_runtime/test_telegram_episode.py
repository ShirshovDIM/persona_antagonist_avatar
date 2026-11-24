"""Replay the actual Telegram update/callback path with no network or player data."""
from pathlib import Path
import unittest
from unittest.mock import Mock

from avatar.private_dialog import PrivateDialog, digest
from avatar.private_service import dispatch_update
from avatar.telegram_episode import ACTION, BUTTON_SECONDS, CONTACT, LAMP, LAMP_DELAY, PanelObserver
from avatar.telegram_episode import PANEL_COMPLETE, PANEL_CONTACT, PANEL_READY
from avatar.telegram_room import Binding
from avatar.v3 import Stage
from avatar.workplace import Workplace


class EpisodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage = Stage()
        cls.workplace = Workplace.load()

    def setUp(self):
        self.now = 100.0
        self.writes = []
        self.message_seq = 0
        self.answer_seq = 1000
        self.transport = Mock()
        self.transport.call.side_effect = self.call
        self.transport.upload.side_effect = self.upload
        self.groups = Mock()
        self.flash = Mock(side_effect=AssertionError("A closed scene must not call a model."))
        self.binding = Binding(self.workplace, self.stage)
        invitation = "OFFLINE_EPISODE_PAIRING_00000"
        self.dm = PrivateDialog(self.binding, self.transport, "test_avatar_bot", digest(invitation),
                                clock=lambda: self.now, responder=self.flash)
        self.dm.episode._sleep = self.advance
        self.message("/start " + invitation)
        self.writes.clear()

    def advance(self, amount):
        self.now += amount

    def call(self, method, payload, *, timeout=None):
        self.writes.append((method, payload, self.now))
        self.answer_seq += 1
        return {"message_id": self.answer_seq}

    def upload(self, method, field, media, mime, payload):
        self.assertEqual((field, mime), ("video_note", "video/mp4"))
        self.assertTrue(Path(media).is_file())
        self.writes.append((method, {**payload, "file": Path(media).name}, self.now))
        return {}

    def message(self, text, **extra):
        self.message_seq += 1
        dispatch_update(self.dm, self.groups, {"message": {
            "from": {"id": 101, "is_bot": False}, "message_id": self.message_seq,
            "chat": {"type": "private", "id": 101}, "text": text, **extra,
        }})

    def callback(self, data, mid, *, sender=101, chat_id=101, chat_type="private"):
        dispatch_update(self.dm, self.groups, {"callback_query": {
            "id": "TEST_LOCAL_CALLBACK", "data": data, "from": {"id": sender, "is_bot": False},
            "message": {"message_id": mid, "chat": {"id": chat_id, "type": chat_type}},
        }})

    def open_panel(self):
        self.message("/episode")
        self.assertEqual([name for name, _, _ in self.writes], ["sendVideoNote", "sendMessage"])
        panel = self.writes[1][1]
        self.assertEqual(panel["text"], PANEL_READY)
        button = panel["reply_markup"]["inline_keyboard"][0][0]
        self.assertEqual(button["text"], ACTION)
        self.assertNotIn("url", button)
        self.assertNotIn("web_app", button)
        self.assertLessEqual(len(button["callback_data"].encode("utf-8")), 64)
        return button["callback_data"], self.answer_seq

    def test_full_player_episode_stays_in_telegram_and_changes_real_stock_take(self):
        data, mid = self.open_panel()
        self.assertEqual(self.writes[0][1]["file"], self.stage.stocks["cold"].name)
        self.callback(data, mid)
        self.assertEqual([name for name, _, _ in self.writes], [
            "sendVideoNote", "sendMessage", "answerCallbackQuery",
            "editMessageText", "editMessageText", "sendVideoNote",
        ])
        self.assertEqual(self.writes[3][1]["text"], PANEL_CONTACT)
        self.assertEqual(self.writes[4][1]["text"], PANEL_COMPLETE)
        self.assertEqual(self.writes[3][1]["reply_markup"], {"inline_keyboard": []})
        self.assertAlmostEqual(self.writes[4][2] - self.writes[3][2], LAMP_DELAY)
        self.assertEqual(self.writes[5][1]["file"], self.stage.stocks["proof"].name)
        self.assertFalse(self.dm.history)  # The press is not a quote attributed to the user.
        self.flash.assert_not_called()
        self.groups.handle.assert_not_called()
        self.callback(data, mid)
        self.assertEqual(self.writes[-1][0], "answerCallbackQuery")
        self.assertEqual(len([w for w in self.writes if w[0] == "sendVideoNote"]), 2)

    def test_other_chat_other_user_and_wrong_message_cannot_change_state(self):
        data, mid = self.open_panel()
        self.callback(data, mid, sender=102)
        self.callback(data, mid, chat_id=-1001, chat_type="supergroup")
        self.assertEqual(len(self.writes), 2)
        self.callback(data, mid + 10)
        self.assertEqual(self.writes[-1][0], "answerCallbackQuery")
        self.assertEqual(len(self.writes), 3)
        self.callback(data, mid)
        self.assertEqual(self.writes[-1][1]["file"], self.stage.stocks["proof"].name)

    def test_old_forwarded_or_stopped_scene_does_not_play_a_proof_take(self):
        self.message("/episode", forward_origin={"type": "user"})
        self.assertNotIn("sendVideoNote", [w[0] for w in self.writes])
        self.writes.clear()
        data, mid = self.open_panel()
        self.advance(BUTTON_SECONDS)
        self.callback(data, mid)
        self.message("/stop")
        self.callback(data, mid)
        self.assertEqual([w[0] for w in self.writes].count("sendVideoNote"), 1)

    def test_budget_cannot_be_bypassed_by_the_two_take_command(self):
        self.dm.media_turns.extend([self.now] * 11)
        self.message("/episode")
        self.assertNotIn("sendVideoNote", [w[0] for w in self.writes])

    def test_observer_does_not_treat_player_click_or_unordered_signal_as_evidence(self):
        actor = PanelObserver()
        self.assertFalse(actor.observe("player.switch", 0))
        self.assertFalse(actor.observe(LAMP, 1))
        self.assertFalse(actor.observe(CONTACT, 2))
        self.assertFalse(actor.observe(LAMP, 3))
        self.assertEqual(actor.mode, "cold")
