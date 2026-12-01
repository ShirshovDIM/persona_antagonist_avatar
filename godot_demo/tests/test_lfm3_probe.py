import unittest

from godot_demo.tools.lfm3_probe import action_grammar, assess, parse_stdout, prompt, scenarios, timings


def step(op, target, by="B", fact=""):
    return {"op": op, "target": target, "by": by, "fact": fact}


class ProbeScoringTests(unittest.TestCase):
    def setUp(self):
        self.states = dict(scenarios())

    def _assess(self, case, causes, *steps):
        return assess(case, self.states[case], {"goal": "task", "causes": causes, "steps": list(steps)})

    def test_filing_requires_arrival_and_currently_valid_address(self):
        self.assertEqual(self._assess("record_open", ["copy"], step("move", "dispatch"),
                                      step("use", "dispatch", fact="copy")), [])
        self.assertIn("use without arrival", self._assess("record_open", ["copy"],
                                                          step("use", "dispatch", fact="copy")))
        self.assertIn("did not submit copy at an eligible registry", self._assess(
            "record_objected", ["copy"], step("move", "dispatch"), step("use", "dispatch", fact="copy")))

    def test_handoff_cannot_invent_a_recipient(self):
        proposed = step("signal", "p8", by="p1", fact="cue")
        self.assertEqual(self._assess("relay_pair", ["contact"], proposed), [])
        self.assertIn("interaction without participant", self._assess("relay_alone", ["cue"], proposed))

    def test_hidden_stamp_never_appears_in_prompt(self):
        self.assertEqual(prompt(self.states["trail_hidden_a"]), prompt(self.states["trail_hidden_b"]))
        self.assertEqual(self._assess("trail_hidden_a", ["lost"], step("move", "market"),
                                      step("observe", "market")), [])
        self.assertIn("plan envelope or unknown cause",
                      self._assess("trail_hidden_a", ["stamp"], step("move", "registry")))

    def test_metrics_do_not_count_load_as_compute(self):
        data = timings("perf: load time = 99.34 ms\nperf: prompt eval time = 12.00 ms / 100 tokens\n"
                       "perf:       eval time = 34.56 ms / 10 runs\n")
        self.assertEqual(data["compute_ms"], 46.56)

    def test_cli_status_marker_does_not_turn_valid_json_into_invalid_plan(self):
        self.assertEqual(parse_stdout('{"x":1} [end of text]'), {"x": 1})
        self.assertEqual(parse_stdout('ignored</think>{"x":1}<|im_end|> [end of text]', "v4"), {"x": 1})

    def test_compact_notation_preserves_actor_target_and_fact(self):
        plan = parse_stdout("basis cue\nsignal p1 p8 cue\n [end of text]", "v5")
        self.assertEqual(plan["steps"], [step("signal", "p8", by="p1", fact="cue")])
        grammar = action_grammar(self.states["relay_alone"])
        self.assertNotIn('"p8"', grammar)
        self.assertIn('"wait " actor', grammar)

    def test_qwen_uses_native_chat_framing_without_changing_game_state(self):
        snapshot = self.states["record_objected"]
        a = prompt(snapshot, "v3", "lfm3")
        b = prompt(snapshot, "v3", "qwen35")
        self.assertEqual(a.removesuffix("<think></think>"), b.removesuffix("<think>\n\n</think>\n\n"))
        self.assertTrue(prompt(snapshot, "v4", "qwen35").endswith("<|im_start|>assistant\n<think>\n"))
