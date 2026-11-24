import unittest
from avatar.turn_order import answer


class TurnOrderTests(unittest.TestCase):
    rows = [
        ("В холле висели часы.", "Остановились на девяти."),
        ("Почему закрыто окно?", "Потому что идёт дождь."),
        ("Я нашёл жёлтую квитанцию.", "Оставьте её здесь."),
        ("Когда придёт смена?", "К концу обхода."),
        ("Ключ на столе.", "Вижу."),
        ("Раздался звонок.", "Уже слышу."),
        ("У двери конверт.", "Не открывайте его."),
        ("Поправка: квитанция синяя.", "Понял, синяя."),
    ]

    def test_first_question_as_distinct_from_first_message(self):
        r=self.rows
        self.assertIn("висели часы", answer("Что я сказал первым?",r))
        self.assertIn("закрыто окно",answer("Какой вопрос я задал первым?",r))
        self.assertIn("придёт смена",answer("А второй?",r+[("Какой вопрос я задал первым?", "Окно.")]))
        self.assertIn("Понял, синяя",answer("Что ты ответил только что?",r))
        self.assertIn("идёт дождь",answer("Что ты ответил на мой первый вопрос?",r))

    def test_actual_turns_are_not_chronology_of_world_events(self):
        self.assertIsNone(answer("Что случилось первым: звонок или дождь?",self.rows))
        self.assertIsNone(answer("Какой год я в итоге назвал и что произошло первым?",self.rows))
        r=[("Сначала приехал лифт, потом погас свет.", "Так и запишем."),("Я забыл про звонок.", "Хорошо.")]
        a=answer("В каком порядке я упомянул звонок, свет и лифт?",r)
        self.assertLess(a.index("лифт"),a.index("свет"));self.assertLess(a.index("свет"),a.index("звонок"))
        before=answer("Что я написал перед сообщением про звонок?",r)
        self.assertIn("Сначала приехал лифт",before)

    def test_anchored_and_scoped(self):
        self.assertIn("Ключ на столе",answer("Что я сказал после вопроса про смену?",self.rows))
        self.assertIn("К концу обхода",answer("Что ты ответил после моего вопроса про смену?",self.rows))
        self.assertIn("не нахожу",answer("Что я сказал после вопроса про дирижабль?",self.rows))
        self.assertIn("доступной",answer("Что я сказал первым?",[]))
        self.assertIn("конверт",answer("Что я написал до поправки про квитанцию?",
                                     [("У двери конверт.", "Понял."),("Поправка про квитанцию.", "Да.")]))

    def test_synthetic_overview_with_gap_explicit(self):
        a=answer("Напомни порядок нашего разговора.",self.rows)
        self.assertIn("висели часы",a);self.assertIn("окно",a);self.assertIn("квитанция синяя",a)
        self.assertLessEqual(len(a),220)
