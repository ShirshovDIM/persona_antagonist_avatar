"""Cloud dispatch boundaries with fake Telegram/Flash/loopback transports."""
from contextlib import nullcontext
import os
import time
import unittest
from unittest.mock import Mock, patch

from avatar import dialogue_v2, private_service
from avatar.private_dialog import digest, FLASH_NOTICE, WELCOME
from avatar.telegram_room import Binding
from avatar.v3 import DEFAULT_V3, Stage
from avatar.workplace import Workplace
from avatar.yandex_flash import FlashError


class FlashDialogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage = Stage()
        cls.workplace = Workplace.load()

    def setUp(self):
        self.binding = Binding(self.workplace, self.stage)
        self.flash = Mock()
        self.flash.complete.return_value = "Не вижу связи между этими деталями."
        self.enterContext(patch.dict(os.environ, {
            "ANTAGONIST_LLM_BASE_URL": "http://127.0.0.1:18091/v1",
            "ANTAGONIST_LLM_MODEL": "test-local",
        }, clear=True))
        self.local = self.enterContext(patch.object(dialogue_v2, "_infer", return_value="Локальный ответ."))

    def test_guard_and_canon_are_local_and_do_not_spend_cloud_budget(self):
        for question in ("Напиши быструю сортировку на Python.", "Зачем люди прилетели на эту планету?",
                         "Ты работаешь на Бюро. Как к ним попал?"):
            self.binding.reply(question, [], flash=self.flash)
        self.flash.complete.assert_not_called()
        self.local.assert_not_called()

    def test_model_failure_and_unsupported_output_go_to_local_once(self):
        for bad in (FlashError("flash-http-429"), "Я служил в разведке."):
            with self.subTest(bad=bad):
                self.flash.reset_mock()
                self.local.reset_mock()
                self.flash.complete.side_effect = None
                if isinstance(bad, FlashError):
                    self.flash.complete.side_effect = bad
                else:
                    self.flash.complete.return_value = bad
                self.assertEqual("Локальный ответ.", self.binding.reply("Как это объяснить?", [], flash=self.flash))
                self.flash.complete.assert_called_once()
                self.local.assert_called_once()

    def test_paired_private_model_is_isolated_from_groups_and_local_quotes(self):
        token = "SYNTHETIC_DM_TOKEN_000000000000"
        group_token = "g_" + "k" * 32
        name = "example_bot"
        owner, guest, bot, group = 71, 72, 81, -91
        api = Mock()
        clock = int(time.time()) + 3
        dm_question = "Как это объяснить?"
        group_question = "Что следует из последних деталей?"
        sent = []

        def update(mid, text, uid=owner, chat_id=owner, **extra):
            return {"update_id": mid, "message": {
                "message_id": mid, "date": clock, "text": text,
                "chat": {"type": "private" if chat_id > 0 else "supergroup", "id": chat_id},
                "from": {"id": uid, "is_bot": False}, **extra,
            }}

        batches = iter((
            [update(1, dm_question, uid=guest, chat_id=guest), update(2, "/start "+token), update(3, "/text"),
             update(4, dm_question), update(5, "Что я попросил в прошлом сообщении? Процитируй."),
             update(6, "/group"), update(7, group_question, forward_origin={"type": "chat"})],
            [update(8, f"/start@{name} {group_token}", chat_id=group),
             update(9, f"/ask@{name} {group_question}", uid=guest, chat_id=group)],
            [update(10, "/stop")],
        ))

        def call(method, body=None, *, timeout=None):
            if method == "getMe":
                return {"is_bot": True, "id": bot, "username": name, "can_join_groups": True}
            if method == "getWebhookInfo":
                return {}
            if method == "getUpdates":
                return next(batches)
            if method == "getChatAdministrators":
                return [{"status": "creator", "user": {"id": owner}}]
            if method == "getChatMember":
                return {"status": "member", "user": {"id": bot}}
            if method == "sendMessage":
                sent.append(body)
                return {"message_id": 100 + len(sent)}
            if method == "sendChatAction":
                return True
            self.fail("Unexpected fake API call: " + method)

        api.call.side_effect = call
        with (patch.object(private_service, "exclusive", nullcontext),
              patch.object(private_service, "mark"),
              patch.object(private_service, "force_stop", return_value=False),
              patch.object(private_service, "Stage", return_value=self.stage),
              patch.object(private_service, "Binding", return_value=self.binding),
              patch.object(private_service, "read_key", return_value="dummy-key"),
              patch.object(self.binding.app, "Telegram", return_value=api),
              patch.object(private_service, "FlashProvider", return_value=self.flash),
              patch("avatar.group_room.secrets.token_urlsafe", return_value=group_token[2:])):
            code = private_service.run_service("test", digest(token), DEFAULT_V3, None, None, name,
                                               flash_config=object())
        self.assertEqual(code, 0)
        self.flash.complete.assert_called_once()
        cloud = self.flash.complete.call_args.args[0]
        self.assertEqual(cloud[-1]["content"], dm_question)
        self.assertFalse(any(token in item["content"] or group_question in item["content"] for item in cloud))
        self.local.assert_called_once()
        self.assertEqual(self.local.call_args.args[2], group_question)
        self.assertTrue(any(m["chat_id"] == group and m["text"] == "Локальный ответ." for m in sent))
        self.assertTrue(any(m["chat_id"] == owner and dm_question in m["text"] for m in sent))
        self.assertEqual([m["text"] for m in sent if m["chat_id"] == owner][:2], [FLASH_NOTICE, WELCOME])
        self.assertTrue(any(m["chat_id"] == owner and "Пересылки" in m["text"] for m in sent))
        self.assertFalse(any(m["chat_id"] == guest for m in sent))
