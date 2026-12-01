"""Negative controls for the offline decision-authority gate."""
import copy
import unittest

from godot_demo.tools.decision_audit import audit, audit_pair


def plan_rows(agent, facts, steps, request="r1"):
    return [
        {"event": "request", "agent": agent, "request_id": request, "context": {"facts": facts}},
        {"event": "reply", "agent": agent, "request_id": request, "source": "fixture",
         "causes": [facts[0]["id"]], "steps": steps},
        *({"event": "step_started", "agent": agent, "request_id": request, "step": copy.deepcopy(step)}
          for step in steps),
    ]


def step(op, target, **args):
    return {"op": op, "target": target, "args": args}


class AuthorityTests(unittest.TestCase):
    def test_record_changed_plan_changes_executor_after_objection(self):
        facts = [{"id": "f4", "kind": "filing_objection", "site": "dispatch"}]
        a = plan_rows("B", facts, [step("move", "market"), step("use", "market", mode="archive")])
        b = plan_rows("B", facts, [step("move", "workshop"), step("observe", "street", seconds=1)])
        self.assertTrue(audit_pair(a, b, experiment="model_substitution")["ok"])
        self.assertFalse(audit_pair(a, a, experiment="model_substitution")["ok"])
        b[-1]["step"] = a[-1]["step"]  # Hidden deterministic continuation.
        self.assertIn("executor changed", audit_pair(a, b, experiment="model_substitution")["errors"][0])

    def test_relay_crowd_author_changes_which_resident_participates(self):
        facts = [{"id": "heard", "kind": "public_cue", "witnesses": ["p1", "p8"]}]
        a = plan_rows("crowd:entry", facts, [step("signal", "p8", speaker="p1")])
        b = plan_rows("crowd:entry", facts, [step("signal", "p1", speaker="p8")])
        self.assertTrue(audit_pair(a, b, experiment="model_substitution")["ok"])

    def test_trail_hidden_change_must_not_change_snapshot(self):
        a = plan_rows("B", [{"id": "f5", "kind": "lost_contact", "last_seen": "corner"}],
                      [step("move", "corner"), step("observe", "street", seconds=1)])
        b = copy.deepcopy(a)
        self.assertTrue(audit_pair(a, b, experiment="hidden_change")["ok"])
        b[0]["context"]["facts"][0]["stamped_site"] = "yard"
        self.assertIn("inputs must be", audit_pair(a, b, experiment="hidden_change")["errors"][0])

    def test_current_choice_menu_fails_even_if_executor_obeys(self):
        rows = plan_rows("B", [{"id": "f1"}], [step("move", "market")])
        rows[0]["context"]["planner_data"] = {"choices": ["market"], "preferred": "market"}
        self.assertIn("forbidden model context", audit(rows, "fixture")["errors"][0])

    def test_no_transport_must_not_start_new_strategic_step(self):
        rows = plan_rows("B", [{"id": "f1"}], [step("move", "market")])
        self.assertTrue(audit(rows[:1], "fixture")["ok"])
        self.assertIn("without current authorized plan", audit(rows[::2], "fixture")["errors"][0])

    def test_provenance_cannot_be_borrowed_from_future_or_other_brain(self):
        rows = plan_rows("crowd:entry", [{"id": "local-cue"}], [step("watch", "market")])
        rows[1]["causes"] = ["B-private-observation"]
        self.assertIn("observation unavailable", audit(rows, "fixture")["errors"][0])

    def test_stale_reply_and_old_step_after_hard_invalidation(self):
        rows = plan_rows("B", [{"id": "f1"}], [step("move", "market")])
        invalidate = {"event": "invalidate", "agent": "B"}
        self.assertIn("stale reply", audit([rows[0], invalidate, rows[1]], "fixture")["errors"][0])
        self.assertIn("without current authorized", audit([*rows[:2], invalidate, rows[2]], "fixture")["errors"][0])

    def test_fixture_and_live_do_not_share_attribution(self):
        rows = plan_rows("B", [{"id": "f1"}], [step("move", "market")])
        self.assertIn("wrong decision source", audit(rows)["errors"][0])
