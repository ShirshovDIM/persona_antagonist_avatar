"""Unit fixtures test the scoring gate only, not Godot behavior."""

import itertools
import unittest

from contest_summary import EXTENDED_MISSIONS, FIRST_HOLDOUT, MISSIONS, POLICIES, PROFILES, evaluation_seeds, gate


def fixture(wins: tuple[int, int, int]) -> list[dict]:
    rows = []
    # Leave careful as a viable player strategy under all boundary counts.
    cell_order = sorted(itertools.product(FIRST_HOLDOUT, MISSIONS, POLICIES), key=lambda key: key[2] == 'careful')
    for profile, b_wins in zip(PROFILES, wins):
        for n, (seed, mission, policy) in enumerate(cell_order):
            status = 'antagonist' if n < b_wins else 'player'
            rows.append({'seed': seed, 'profile': profile, 'mission': mission, 'policy': policy,
                         'status': status, 'integrity': [], 'reason': 'unit-fixture',
                         'physical_uses': [{'point': 'exit'}] if status == 'player' else [],
                         'observed': [{'kind': 'outcome', 'winner': status}], 'native_city_physics': True,
                         'motion_completion': {role: {'unrecovered_stuck': False} for role in ('player', 'antagonist')}})
    return rows


class GateTest(unittest.TestCase):
    def test_inclusive_boundaries(self):
        for wins, expected in [((10, 11, 11), False), ((11, 11, 11), True),
                               ((18, 18, 18), True), ((18, 18, 19), False)]:
            with self.subTest(total=sum(wins)):
                result = gate(fixture(wins), FIRST_HOLDOUT)
                self.assertEqual((result['min_b'], result['max_b']), (33, 54))
                self.assertEqual(result['total_balance'], expected)
                self.assertEqual(result['passes'], expected)

    def test_profile_floor_independent_of_overall(self):
        result = gate(fixture((10, 14, 14)), FIRST_HOLDOUT)
        self.assertTrue(result['total_balance'])
        self.assertFalse(result['profile_balance'])
        self.assertFalse(result['passes'])

    def test_timeout_and_unrecovered_movement_fail_separately(self):
        for mode in ['timeout', 'stuck']:
            with self.subTest(mode=mode):
                rows = fixture((13, 13, 13))
                if mode == 'timeout':
                    rows[-1]['status'] = 'timeout'
                else:
                    rows[-1]['motion_completion']['antagonist']['unrecovered_stuck'] = True
                result = gate(rows, FIRST_HOLDOUT)
                self.assertTrue(result['total_balance'])
                self.assertFalse(result['completion_ok'])
                self.assertFalse(result['passes'])

    def test_player_must_win_in_all_cities_and_pairings(self):
        for area in [dict(seed=FIRST_HOLDOUT[0]), dict(profile='cold', mission='record')]:
            rows = fixture((13, 13, 13))
            for row in rows:
                if all(row[key] == value for key, value in area.items()):
                    row['observed'] = []  # a status alone isn't a proven physical win
            self.assertFalse(gate(rows, FIRST_HOLDOUT)['player_access'])

    def test_seed_registry(self):
        self.assertEqual(evaluation_seeds(1), FIRST_HOLDOUT + (
            1670543255, 671385411, 400974205, 18570602, 1892937365, 1069048395))
        self.assertEqual(len(set().union(*(set(evaluation_seeds(v)) for v in (1, 2, 3, 4)))), 40)

    def test_expanded_denominator_and_receipts(self):
        for n, limits in [(4, (54, 90)), (10, (135, 225))]:
            seeds = evaluation_seeds(5)[:n]
            rows = []
            for seed, profile, mission, policy in itertools.product(seeds, PROFILES, EXTENDED_MISSIONS, POLICIES):
                b_wins = policy == "careful"
                event, proof, b_reason, player_reason = {
                    "capture": ("caught", "observer_caught_verified", "player_caught", "player_escaped"),
                    "trail": ("filed", "observer_filing_verified", "trail_filed", "trail_delivered"),
                }.get(mission, ("", "", "core-fixture", "core-fixture"))
                status = "antagonist" if b_wins else "player"
                observed = [{"kind": "outcome", "winner": status}]
                if event and b_wins:
                    observed.append({"kind": "pursuit", "event": event, proof: False})
                rows.append({"seed": seed, "profile": profile, "mission": mission, "policy": policy,
                             "status": status, "integrity": [], "reason": b_reason if b_wins else player_reason,
                             "physical_uses": [{"point": "exit"}] if not b_wins else [], "observed": observed,
                             "native_city_physics": True, "motion_completion": {
                                 role: {"unrecovered_stuck": False} for role in ("player", "antagonist")}})
            failed = gate(rows, seeds, EXTENDED_MISSIONS)
            self.assertEqual((failed["min_b"], failed["max_b"]), limits)
            self.assertFalse(failed["pursuit_ok"])
            for row in rows:
                for event in row["observed"]:
                    for key in ["observer_caught_verified", "observer_filing_verified"]:
                        if key in event:
                            event[key] = True
            self.assertTrue(gate(rows, seeds, EXTENDED_MISSIONS)["passes"])


if __name__ == '__main__':
    unittest.main(verbosity=2)
