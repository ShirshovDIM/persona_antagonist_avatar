"""Contract checks entirely offline, with a fake cloud and a real loopback socket."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import http.client
import io
import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from godot_demo.tools import director as m


FOLDER = "syntheticfolder123"
FAKE_KEY = "synthetic_api_key_only"


def state(role="antagonist", **changes):
    return {
        "role": role, "profile": "proof", "phase": "evidence", "event": "clue",
        "zone": "court", "near_count": 4, "sprinting": False, "has_clue": True, "route": "none",
    } | changes


def provider_response(text, **updates):
    return {
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {
                "type": "message", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": text}],
            },
        ],
    } | updates


class FakeCloud:
    def __init__(self):
        self.calls = []

    def __call__(self, request, headers):
        self.calls.append((request, dict(headers)))
        action = "inspect" if request["model"].endswith("/aliceai-llm-flash") else "part"
        return provider_response(action)


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.cloud = FakeCloud()
        self.director = m.Director(FOLDER, FAKE_KEY, self.cloud)

    def test_distinct_models_and_observations_for_each_role(self):
        self.assertEqual(self.director.decide(state()), {"action": "inspect", "model": "aliceai-llm-flash"})
        self.assertEqual(self.director.decide(state("crowd")), {"action": "part", "model": "deepseek-v4.1-flash"})
        (actor, headers), (crowd, _) = self.cloud.calls
        self.assertIn("Доказательный", actor["instructions"])
        self.assertEqual(json.loads(actor["input"])["profile"], "proof")
        self.assertNotIn("profile", json.loads(crowd["input"]))
        self.assertNotIn("has_clue", json.loads(crowd["input"]))
        self.assertFalse(actor["store"])
        self.assertFalse(crowd["store"])
        self.assertNotIn("tools", actor)
        self.assertNotIn("tools", crowd)
        self.assertEqual(headers["x-data-logging-enabled"], "false")

    def test_invalid_state_never_reaches_cloud(self):
        cases = (
            state(person_name="not an accepted field"), state(role="operator"), state(event="something free text"),
            state(profile=None), state(zone=["avenue"]), state(sprinting=1), state(has_clue="yes"),
            state(near_count=True), state(near_count=-1), state(near_count=13), state(near_count=3.5), [],
            {k: v for k, v in state().items() if k != "role"},
        )
        for bad in cases:
            with self.subTest(bad=bad), self.assertRaisesRegex(m.DecisionError, "invalid-state"):
                self.director.decide(bad)
        self.assertEqual(self.cloud.calls, [])

    def test_profile_and_evidence_set_the_only_offered_moves(self):
        for profile in ("cold", "irony", "proof"):
            with self.subTest(profile=profile):
                entered = state(profile=profile, phase="approach", event="entered", has_clue=False)
                self.assertEqual(m._allowed_actions(entered), ("watch", "shadow"))
                spotted = entered | {"event": "spotted"}
                expected = ("watch", "shadow", "challenge") if profile == "irony" else ("watch", "shadow")
                self.assertEqual(m._allowed_actions(spotted), expected)
        self.assertEqual(m._allowed_actions(state()), ("watch", "shadow", "inspect"))
        crossed = state(event="bypass", phase="crossing", route="service")
        self.assertEqual(m._allowed_actions(crossed), ("watch", "shadow", "inspect", "yield"))
        self.assertEqual(m._allowed_actions(state("crowd", has_clue=False)), m.ACTIONS["crowd"])

    def test_no_evidence_rejects_unoffered_proof_challenge_but_allows_irony(self):
        prompts = []

        def defy_prompt(request, _):
            prompts.append(request["instructions"])
            return provider_response("challenge")

        director = m.Director(FOLDER, FAKE_KEY, defy_prompt)
        spotted = state(profile="proof", phase="approach", event="spotted", has_clue=False)
        with self.assertRaisesRegex(m.DecisionError, "cloud-invalid-action"):
            director.decide(spotted)
        self.assertNotIn("challenge", prompts[-1])
        self.assertNotIn("inspect", prompts[-1])
        self.assertTrue(prompts[-1].endswith("watch, shadow"))
        self.assertEqual(director.decide(spotted | {"profile": "irony"})["action"], "challenge")
        self.assertTrue(prompts[-1].endswith("watch, shadow, challenge"))
        self.assertEqual(len(prompts), 2)

    def test_invalid_cloud_action_is_not_recovered_or_retried(self):
        actor = m.ACTIONS["antagonist"]
        for text in ("part", "inspect.", "inspect and watch", '{"action":"inspect"}', "", "watch\nshadow"):
            with self.subTest(text=text), self.assertRaisesRegex(m.DecisionError, "cloud-invalid-action"):
                m._extract_action(provider_response(text), actor)
        with self.assertRaisesRegex(m.DecisionError, "cloud-invalid-action"):
            m._extract_action(provider_response("inspect"), m.ACTIONS["crowd"])
        with self.assertRaisesRegex(m.DecisionError, "cloud-invalid-output"):
            m._extract_action(provider_response("watch", output=[{"type": "function_call"}]), actor)
        with self.assertRaisesRegex(m.DecisionError, "cloud-token-limit"):
            m._extract_action(
                provider_response("watch", status="incomplete", incomplete_details={"reason": "max_output_tokens"}),
                actor,
            )

    def test_both_caps_include_failed_attempts(self):
        def fail_first(request, headers):
            self.cloud(request, headers)
            if len(self.cloud.calls) == 1:
                raise m.DecisionError("cloud-connection-failed", 503)
            return provider_response("part" if "deepseek" in request["model"] else "watch")

        director = m.Director(FOLDER, FAKE_KEY, fail_first, total_budget=3, role_budget=2)
        with self.assertRaisesRegex(m.DecisionError, "cloud-connection-failed"):
            director.decide(state())
        director.decide(state())
        with self.assertRaisesRegex(m.DecisionError, "budget"):
            director.decide(state())
        director.decide(state("crowd"))
        with self.assertRaisesRegex(m.DecisionError, "budget"):
            director.decide(state("crowd"))
        self.assertEqual(director.attempts(), {"antagonist": 2, "crowd": 1})
        self.assertEqual(len(self.cloud.calls), 3)

    def test_busy_role_does_not_block_the_other(self):
        started, release = threading.Event(), threading.Event()

        def transport(request, _):
            if "aliceai" in request["model"]:
                started.set()
                release.wait(3)
                return provider_response("inspect")
            return provider_response("part")

        director = m.Director(FOLDER, FAKE_KEY, transport)
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(director.decide, state())
            try:
                self.assertTrue(started.wait(2))
                with self.assertRaisesRegex(m.DecisionError, "role-busy"):
                    director.decide(state())
                self.assertEqual(director.decide(state("crowd"))["action"], "part")
            finally:
                release.set()
            self.assertEqual(first.result(timeout=3)["action"], "inspect")

    def test_access_denied_disables_only_its_role(self):
        def deny_actor(request, _):
            if "aliceai" in request["model"]:
                raise m.DecisionError("cloud-access-403", 503)
            return provider_response("flow")

        director = m.Director(FOLDER, FAKE_KEY, deny_actor)
        with self.assertRaisesRegex(m.DecisionError, "cloud-access-403"):
            director.decide(state())
        with self.assertRaisesRegex(m.DecisionError, "cloud-access-disabled"):
            director.decide(state())
        self.assertEqual(director.decide(state("crowd"))["action"], "flow")
        self.assertEqual(director.attempts(), {"antagonist": 1, "crowd": 1})

    def test_loopback_post_auth_origin_schema_and_size(self):
        with m._bridge(self.director) as (url, token):
            target = urlsplit(url)
            self.assertEqual(target.hostname, "127.0.0.1")
            base = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}

            def call(body, **header_changes):
                connection = http.client.HTTPConnection(target.hostname, target.port, timeout=3)
                try:
                    connection.request("POST", target.path, body, headers=base | header_changes)
                    with connection.getresponse() as response:
                        return response.status, json.loads(response.read())
                finally:
                    connection.close()

            clean = json.dumps(state()).encode()
            self.assertEqual(call(clean, Authorization="Bearer wrong")[0], 401)
            self.assertEqual(call(clean, Origin="https://test.invalid")[0], 403)
            self.assertEqual(call(clean, Host=f"test.invalid:{target.port}")[0], 403)
            self.assertEqual(call(clean, **{"Content-Type": "text/plain"})[0], 415)
            self.assertEqual(call(b"x" * (m.STATE_BYTES + 1))[0], 413)
            self.assertEqual(call(b"{")[0], 400)
            self.assertEqual(call(clean[:-1] + b', "role": "crowd"}')[0], 400)
            self.assertEqual(self.cloud.calls, [])
            self.assertEqual(call(clean), (200, {"action": "inspect", "model": "aliceai-llm-flash"}))
            self.assertEqual(len(self.cloud.calls), 1)

    def test_play_supplies_ephemeral_nonce_and_passes_godot_user_arguments(self):
        stdout = io.StringIO()
        with patch.object(m, "_read_key", return_value=FAKE_KEY), patch.object(
            m.subprocess, "run", return_value=subprocess.CompletedProcess([], 0),
        ) as run, redirect_stdout(stdout):
            result = m.main([
                "play", "--godot", sys.executable, "--folder-id", FOLDER, "--key-file",
                str(Path(sys.executable).resolve()), "--", "--headless", "--", "--smoke-live",
            ])
        self.assertEqual(result, 0)
        args = run.call_args
        self.assertEqual(args.args[0][-3:], ["--headless", "--", "--smoke-live"])
        env = args.kwargs["env"]
        self.assertRegex(env["FB_DEMO_DIRECTOR_URL"], r"^http://127\.0\.0\.1:\d+/decide$")
        self.assertNotEqual(env["FB_DEMO_DIRECTOR_TOKEN"], FAKE_KEY)
        self.assertNotIn(env["FB_DEMO_DIRECTOR_TOKEN"], stdout.getvalue())
        self.assertNotIn(FAKE_KEY, stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
