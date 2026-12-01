"""The model can choose a real alternative but cannot grant itself a win."""
import json
import unittest

from godot_demo.tools import director
from godot_demo.tools.strategy_contract import MAPS


class StrategyV2(unittest.TestCase):
    def packet(self, profile="irony", stage=0):
        moves = MAPS["profiles"][profile]["stages"][stage]["choices"]
        return dict(version=2, role="antagonist", profile=profile, mission="witness",
                    stage=stage, zone="service", near_count=2, seen=True, sprinting=False,
                    event="stage_done" if stage else "initiative", choices=moves[:],
                    preferred=moves[0], travel={a: "short" for a in moves}, last_public_use="none")

    def test_each_goal_has_two_different_physical_operations_on_disjoint_sites(self):
        reasons = set()
        for profile, card in MAPS["profiles"].items():
            reasons.add(card["reason"])
            for case, sites in card["sites"].items():
                self.assertFalse(set(sites[0]) & set(sites[1]), (profile, case))
                for stage in (0, 1):
                    s = self.packet(profile, stage) | {"mission": case}
                    self.assertEqual(director.validate_state(s), s)
                    for move in s["choices"]:
                        op = MAPS["actions"][move]
                        self.assertEqual(len(op["work"]), 2)
                        self.assertAlmostEqual(sum(x["sec"] for x in op["work"]), op["hold"])
                        self.assertGreater(op["hold"], 0)
                        self.assertIn(move, director._allowed_actions(s))
        self.assertEqual(len(reasons), 3)

    def test_fake_provider_changes_course_without_minting_receipts(self):
        choices = self.packet()["choices"]
        def cloud(request, _):
            self.assertFalse(request["store"])
            self.assertIn("слушател", request["instructions"])
            self.assertNotIn("winner", request["input"])
            return {"status":"completed", "output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":choices[1]}]}]}
        actual = director.Director("syntheticfolder123", "unused", cloud).decide(self.packet())
        self.assertEqual(actual, {"model":"aliceai-llm-flash","action":choices[1]})

    def test_model_not_allowed_to_forge_work_or_change_role_or_expose_coordinates(self):
        s = self.packet()
        for changes in ({"choices":["win"]}, {"choices":["take_original"]}, {"stage":1}, {"travel":{"x":"near"}},
                        {"coords":[3,4]}, {"near_count":True}, {"role":"crowd"}, {"choices":[s["preferred"]]*2},
                        {"preferred":"seal_copy"}, {"event":"player_finished"}):
            with self.subTest(changes=changes), self.assertRaises(director.DecisionError):
                director.validate_state(s | changes)
        with self.assertRaises(director.DecisionError):
            director._decode_state(b'{"version":2,"version":2}')

    def test_civilians_do_not_get_strategic_information(self):
        s = dict(version=2, role="crowd", profile="public", mission="relay", stage=0, event="signal",
                 zone="court", near_count=2, sprinting=False, seen=False,
                 choices=["cluster","part","pause"], preferred="part")
        director.validate_state(s)
        req = director._request_body("syntheticfolder123",s,director._allowed_actions(s))
        view = json.loads(req["input"])
        self.assertTrue({"last_public_use","profile","travel","seen","stage"}.isdisjoint(view))
        self.assertTrue(req["model"].endswith("/deepseek-v4.1-flash"))
        for patch in ({"event":"objection"}, {"choices":["disperse"]}, {"profile":"proof"}, {"stage":1}):
            with self.assertRaises(director.DecisionError):
                director.validate_state(s | patch)


    def test_pursuit_strategy_never_receives_a_live_position_or_an_unearned_stamp(self):
        s = dict(version=3, role="antagonist",profile="proof",mission="trail",state="search",
                 event="lost",zone="service",near_count=1,seen=False,choices=["check_last","watch_market"],preferred="check_last")
        director.validate_state(s)
        body = director._request_body("syntheticfolder123",s,director._allowed_actions(s))
        self.assertIn("оттиск",body["instructions"])
        self.assertFalse(body["store"])
        for invalid in (s|{"player_xyz":[1,1,1]}, s|{"choices":["file_workshop"],"preferred":"file_workshop"},
                        s|{"choices":["win"],"preferred":"win"}, s|{"role":"crowd"}):
            with self.assertRaises(director.DecisionError): director.validate_state(invalid)
        director.validate_state(s|{"state":"file","event":"filing","choices":["file_workshop"],"preferred":"file_workshop"})
