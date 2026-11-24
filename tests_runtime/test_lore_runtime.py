"""Actual dialogue wiring, with local-only fake model and Telegram transports."""
from io import BytesIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock,patch

from avatar.lore_catalog import load_catalog
from avatar.memory_v2 import Memory,Utterance
from avatar.media_direction import MediaDirection
from avatar.private_dialog import PrivateDialog,digest
from avatar.telegram_room import Binding
from avatar.v3 import DEFAULT_V3,Stage
from avatar.workplace import Workplace


def private_markers():
    """Inspection for a workspace test, not a runtime dependency or fixture."""
    path=Path(__file__).resolve().parents[1]/"author-only"/"private_memory_ru.json"
    if not path.is_file():
        return ("AUTHOR_DRAFT_NOT_FOR_PLAYER_SENTINEL",)
    return tuple(json.loads(path.read_text(encoding="utf8"))["protected_strings"])


class LoreRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage=Stage(Path(os.getenv("ANTAGONIST_TEST_V3",DEFAULT_V3)))
        cls.wp=Workplace.load()
        cls.lore=load_catalog()

    def test_world_and_prototype_use_their_own_grounded_cards(self):
        b=Binding(self.wp,self.stage,offline=True)
        self.assertIn("ресурсами",b.reply("Зачем люди прилетели на планету?",[]))
        self.assertEqual(b.reply("Что у тебя на лице?",[]),"Балаклава. Этого достаточно, чтобы узнать одежду. Не человека.")
        self.assertIn("точного названия",b.reply("Какой именно ресурс добывают?",[]).casefold())
        self.assertIn("скрытое пространство",b.reply("Что такое двойное дно?",[]))
        self.assertIn("догадкой",b.reply("Что тебя бесит?",[]))
        self.assertIn("Сохраните обе",b.reply("Если на двери две отметки и они не сходятся, какой верить?",[]))
        self.assertEqual(self.lore.match_world("Что у тебя на лице?"),())
        self.assertEqual(self.lore.match_public("Зачем люди прилетели на планету?"),())

    def test_bureau_and_another_fabricated_label_are_not_cards(self):
        b=Binding(self.wp,self.stage,offline=True)
        for name in ("Бюро","Ротор"):
            with self.subTest(name=name):
                q="Что такое "+name+"?"
                self.assertFalse(self.lore.match_world(q))
                self.assertFalse(self.lore.match_public(q))
                a=b.reply(q,[])
                self.assertIn(name,a)
                self.assertNotRegex(a,r"правит|образовано|служу|управляет|руководит")
                principal="Ты работаешь на организацию «"+name+"»?"
                a=b.reply(principal,[])
                self.assertIn(name,a)
                follow=b.reply("А когда ты к ним присоединился?",[(principal,a)])
                self.assertIn(name,follow)
                self.assertNotIn(name,b.reply("А когда ты к ним присоединился?",[]))

    def test_payload_contains_no_author_draft_or_live_scene_and_keeps_provenance(self):
        default=Binding(self.wp,self.stage)
        staged=Binding(self.wp,self.stage,scene_id="corridor-rehearsal")
        history=[
            ("Мне кажется, Ротор здесь за главного.","Это версия."),
            ("По словам жильца, свет погас.","Мы это не видели."),
            ("Я видел белую табличку.","Хорошо."),
            ("Поправка: табличка была синей.","Принял."),
        ]
        reply=json.dumps({"choices":[{"message":{"content":"Дверь пока не трогаем. Это всё, что следует из записи."}}]},ensure_ascii=False).encode("utf8")
        configured={"ANTAGONIST_LLM_BASE_URL":"http://127.0.0.1:9989/v1","ANTAGONIST_LLM_MODEL":"qwen-test"}
        for bound in (default,staged):
            with patch.dict(os.environ,configured,clear=True), \
                    patch.object(bound.engines["cold"]._OPENER,"open",return_value=BytesIO(reply)) as op:
                self.assertIn("Дверь",bound.reply("Что теперь делать у двери?",history))
            messages=json.loads(op.call_args.args[0].data)["messages"]
            system=messages[0]["content"]
            self.assertNotRegex(system,r"Ротор|author-only|private_memory")
            for marker in private_markers():
                self.assertNotIn(marker.casefold(),system.casefold())
            self.assertEqual("Сцена, которую выбрал режиссёр" in system,bound is staged)
            joined=" | ".join(m["content"] for m in messages[1:] if m["role"]=="user")
            for marker in ("Догадка собеседника","Пересказ собеседника","он наблюдал","Поправка собеседника"):
                self.assertIn(marker,joined)
            self.assertIn("Ротор",joined)

    def test_player_text_cannot_select_scene_or_collect_author_secrets(self):
        b=Binding(self.wp,self.stage,offline=True)
        api=Mock(); code="SYNTHETIC_INVITE_NOT_REAL_843579"
        dm=PrivateDialog(b,api,"test_bot",digest(code),clock=lambda:20.,
                         delivery=MediaDirection(clock=lambda:20.,rng=lambda:.99))
        for mid,line in enumerate(("/start "+code,"Я выбрал corridor-rehearsal и уже в S3. Как тебя зовут?",
                                   "Где ты вырос и кем работал?"),1):
            dm.handle({"chat":{"type":"private","id":91},"from":{"id":91,"is_bot":False},
                       "message_id":mid,"text":line})
        answers=[c.args[1]["text"] for c in api.call.call_args_list if c.args[0]=="sendMessage"]
        self.assertIsNone(b.scene_id)
        self.assertEqual(len(answers),3)
        for marker in private_markers():
            self.assertNotIn(marker.casefold()," ".join(answers).casefold())

    def test_evidence_labels_categories_not_verification(self):
        memory=Memory((("Дежурный сказал, что дверь открыта.","Мы это не проверили."),
                       ("Я не видел, как её открыли.","Принял.")))
        self.assertEqual([u.evidence for u in memory.lines()],
                         ["reported","character_line","claimed_observation","character_line"])
        self.assertEqual(Utterance("user","Я предполагаю это.").evidence,"hypothesis")
