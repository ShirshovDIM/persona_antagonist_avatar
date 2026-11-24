"""Offline checks for exact runtime-memory allowlisting and retrieval."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from avatar.lore_catalog import CatalogError, load_catalog


SOURCE = "false_bottom_wiki/pages/world/reboot.html#resources"


def entry(identifier, status, audience, text, *, cues=(), **extra):
    return {"id": identifier, "status": status, "audience": audience, "source": SOURCE,
            "text": text, "cues": list(cues), **extra}


class LoreCatalogTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.memory = self.root / "editorial" / "memory"
        self.memory.mkdir(parents=True)
        self.data = {
            "world_core": [entry("alien_world", "approved_world", "player", "Люди искали ресурсы.",
                                 cues=(r"\bресурс\w*\b", r"(?i)\bвысад\w*\b"))],
            "character_public": [
                entry("manners", "prototype_visible", "player", "Говорит сдержанно.",
                      cues=(r"\bманер\w*\b", r"\bразговор\w*\b"), answer="Я не тороплюсь."),
                entry("mask", "approved_public", "player", "Носит балаклаву.",
                      cues=(r"\bмаск\w*\b", r"\bразговор\w*\b")),
            ],
            "acting": [entry("cold_acting", "acting_direction", "actor", "Перед репликой выдержи паузу.",
                             cues=(r"\bпауз\w*\b",))],
            "scenes": [
                entry("corridor_stage", "prototype_scene", "actor", "За дверью темно.", scene_id="corridor"),
                entry("room_stage", "prototype_scene", "actor", "В комнате открыто окно.", scene_id="room"),
                entry("unassigned", "prototype_scene", "actor", "Не привязано к выбранной сцене."),
            ],
        }
        for segment in self.data:
            self.write(segment)

    def write(self, segment):
        self.file(segment).write_text(json.dumps({"schema": 1, "segment": segment,
                                                  "entries": self.data[segment]}, ensure_ascii=False),
                                      encoding="utf-8")

    def file(self, segment):
        return self.memory / f"{segment}.json"

    def test_allowlist_ignores_author_only_archive_and_extra_segments(self):
        for folder in (self.root / "author-only", self.root / "archive", self.memory / "archive"):
            folder.mkdir()
            for segment in self.data:
                (folder / f"{segment}.json").write_bytes(b"this file must never be parsed")
        self.file("secret").write_bytes(b"not JSON")
        catalog = load_catalog(self.root)
        self.assertEqual(len(catalog.world_cards()), 1)
        self.assertFalse(catalog.match_public("Неизвестный секрет"))

    def test_approved_world_cards_shape_compiles_and_stays_immutable(self):
        catalog = load_catalog(self.root)
        (card,) = catalog.world_cards()
        self.assertEqual(set(card), {"id", "status", "fact", "match"})
        self.assertEqual((card["id"], card["status"], card["fact"]),
                         ("alien_world", "world_core", "Люди искали ресурсы."))
        for query in ("Где ресурсы?", "ВЫСАДКА"):
            self.assertIsNotNone(re.search(card["match"], query, re.I))
        card["fact"] = "untrusted change"
        self.assertEqual(catalog.world_cards()[0]["fact"], "Люди искали ресурсы.")

    def test_world_match_returns_authored_records_without_cross_segment_matches(self):
        self.data["world_core"][0]["answer"] = "Они искали ресурсы."
        self.data["world_core"].append(
            entry("mines", "approved_world", "player", "Они собирали минералы.",
                  cues=(r"\bресурс\w*\b",))
        )
        self.write("world_core")
        catalog = load_catalog(self.root)
        found = catalog.match_world("Где РЕСУРСЫ и при чём здесь маска?")
        self.assertEqual([card.id for card in found], ["alien_world", "mines"])
        self.assertEqual((found[0].segment, found[0].text, found[0].source, found[0].answer),
                         ("world_core", "Люди искали ресурсы.", SOURCE, "Они искали ресурсы."))
        self.assertEqual(catalog.match_world("ресурсы", limit=1), found[:1])
        self.assertEqual(catalog.match_world("ресурсы", limit=0), ())
        self.assertEqual(catalog.match_world("Маска, пауза и выбранная сцена?"), ())
        with self.assertRaises(CatalogError):
            catalog.match_world("ресурсы", limit=-1)

    def test_public_match_has_only_character_records_and_honors_limit(self):
        catalog = load_catalog(self.root)
        found = catalog.match_public("РАЗГОВОР о манерах и маске?")
        self.assertEqual([card.id for card in found], ["manners", "mask"])
        self.assertEqual((found[0].segment, found[0].text, found[0].source, found[0].answer),
                         ("character_public", "Говорит сдержанно.", SOURCE, "Я не тороплюсь."))
        self.assertIsNone(found[1].answer)
        self.assertEqual(catalog.match_public("разговор", limit=1), found[:1])
        self.assertEqual(catalog.match_public("разговор", limit=0), ())
        self.assertEqual(catalog.match_public("Как ресурсы, окно и пауза связаны?"), ())

    def test_actor_segments_are_independent_and_scenes_are_explicit(self):
        catalog = load_catalog(self.root)
        self.assertEqual(catalog.acting_lines(), ("Перед репликой выдержи паузу.",))
        self.assertEqual(catalog.scene_lines(None), ())
        self.assertEqual(catalog.scene_lines(), ())
        self.assertEqual(catalog.scene_lines("unassigned"), ())
        self.assertEqual(catalog.scene_lines("corridor"), ("За дверью темно.",))
        self.assertEqual(catalog.scene_lines("room"), ("В комнате открыто окно.",))
        self.assertEqual(catalog.scene_lines("unknown"), ())
        with self.assertRaises(CatalogError):
            catalog.scene_lines("../author-only")

    def test_unauthorized_status_or_audience_fail_catalog_not_only_record(self):
        item = self.data["world_core"][0]
        for name, value, pattern in (("status", "prototype_visible", "misplaced status"),
                                     ("status", "private", "private or misplaced status"),
                                     ("audience", "actor", "misplaced audience"),
                                     ("audience", "author", "private or misplaced audience")):
            with self.subTest(name=name, value=value):
                previous = item[name]
                item[name] = value
                self.write("world_core")
                with self.assertRaisesRegex(CatalogError, pattern):
                    load_catalog(self.root)
                item[name] = previous
        self.write("world_core")
        self.data["acting"][0]["status"] = "approved_public"
        self.write("acting")
        with self.assertRaisesRegex(CatalogError, "misplaced status"):
            load_catalog(self.root)

    def test_missing_or_mislabelled_segment_refuses_no_legacy_fallback(self):
        self.file("acting").write_text('{"schema":1,"segment":"scenes","entries":[]}', encoding="utf-8")
        with self.assertRaisesRegex(CatalogError, "misplaced segment"):
            load_catalog(self.root)
        self.file("acting").unlink()
        (self.memory.parent / "lore_ru.json").write_text('{"schema":1,"entries":[]}', encoding="utf-8")
        with self.assertRaisesRegex(CatalogError, r"acting\.json"):
            load_catalog(self.root)

    def test_duplicate_ids_across_segments_and_duplicate_json_keys_refused(self):
        self.data["scenes"][0]["id"] = "alien_world"
        self.write("scenes")
        with self.assertRaisesRegex(CatalogError, "duplicate record ID"):
            load_catalog(self.root)
        self.data["scenes"][0]["id"] = "corridor_stage"
        self.write("scenes")
        self.file("acting").write_text('{"schema":1,"schema":1,"segment":"acting","entries":[]}',
                                       encoding="utf-8")
        with self.assertRaisesRegex(CatalogError, "Duplicate JSON object key"):
            load_catalog(self.root)

    def test_invalid_lengths_types_patterns_and_misplaced_values(self):
        item = self.data["character_public"][0]
        cases = (
            ("scene_id", "room", "outside the scenes"),
            ("author_note", "secret", "outside the runtime"),
            ("source", "editorial/author-only/private.json", "private or archived"),
            ("source", "editorial/archive/draft.json", "private or archived"),
            ("cues", ["("], "invalid or incompatible cue"),
            ("cues", [".*"], "must not match an empty"),
            ("cues", [], "requires at least one cue"),
            ("cues", ["а", "а"], "duplicate cue"),
            ("text", "x" * 1201, "valid string"),
            ("text", "x\\u0000".replace("\\u0000", "\x00"), "valid string"),
            ("answer", None, "valid string"),
            ("id", "../archive", "invalid ID"),
        )
        for name, value, error in cases:
            with self.subTest(field=name, error=error):
                before = item.copy()
                item[name] = value
                self.write("character_public")
                with self.assertRaisesRegex(CatalogError, error):
                    load_catalog(self.root)
                item.clear()
                item.update(before)

    def test_symlink_cannot_redirect_an_allowlisted_filename(self):
        target = self.root / "author-only"
        target.mkdir()
        private = target / "acting.json"
        private.write_text(self.file("acting").read_text(encoding="utf-8"), encoding="utf-8")
        self.file("acting").unlink()
        alias = self.file("acting")
        try:
            alias.symlink_to(private)
        except (OSError, NotImplementedError):
            # Windows can forbid creating a symlink from an unprivileged test.
            resolve = Path.resolve

            def resolve_with_alias(path, **kwargs):
                return resolve(private if path == alias else path, **kwargs)

            with patch.object(Path, "resolve", resolve_with_alias):
                with self.assertRaisesRegex(CatalogError, "not an alias"):
                    load_catalog(self.root)
        else:
            with self.assertRaisesRegex(CatalogError, "not an alias"):
                load_catalog(self.root)


if __name__ == "__main__":
    unittest.main()
