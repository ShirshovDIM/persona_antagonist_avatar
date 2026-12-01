import unittest
from performance_rev2.hand_score import DIGITS,live,take


class HandActingTests(unittest.TestCase):
    def test_each_actor_hand_has_bounded_independent_digits(self):
        for shot in ("tea","senior","director","wait"):
            for side in ("L","R"):
                curve=[take(shot,side,n/24)[0] for n in range(126)]
                for c in zip(*curve):
                    self.assertGreaterEqual(min(c),0);self.assertLessEqual(max(c),.65)
                    self.assertGreater(max(c)-min(c),.005,(shot,side))
                self.assertTrue(any(len(set(v))>=4 for v in curve))

    def test_cup_locks_then_lifts_badge_opposes_and_roll_changes_hands(self):
        self.assertGreater(take("tea","R",.34)[0][1]-take("tea","R",.30)[0][1],0)
        self.assertGreater(take("tea","R",.54)[0][0],.52)
        self.assertGreater(take("director","L",.53)[1],.9)
        self.assertLess(take("director","R",.53)[1],.01)
        self.assertGreater(take("wait","R",.67)[0][2],take("wait","L",.67)[0][2]+.22)
        self.assertGreater(take("wait","L",1.83)[0][2],take("wait","R",1.83)[0][2]+.23)

    def test_speech_hand_explains_on_two_distinct_beats_then_releases(self):
        a=live("proof","R",.63,.6,1.8);b=live("proof","R",1.85,.6,1.8)
        self.assertLess(a[1],.13);self.assertGreater(a[2],.40);self.assertLess(b[2],.18)
        self.assertNotEqual(b,live("cold","R",1.85,.6,1.8))
        self.assertEqual(len(a),len(DIGITS))
