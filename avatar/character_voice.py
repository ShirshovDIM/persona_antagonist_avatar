"""Public personality and a few authored beats. None of them establish biography."""
import re


_GREET = re.compile(
    r"(?:привет(?:ствую)?|здравствуй(?:те)?|здор[оó]во|добрый (?:день|вечер)|доброе утро)[.!?… ]*",
    re.I,
)
_INTRO = re.compile(
    r"(?:(?:ну|а|так|давай(?:те)?)[, ]+)*"
    r"(?:(?:расскажи(?:те)?|рассказать|поведай(?:те)?)(?:\s+(?:мне|нам|немного|что-нибудь|побольше)){0,3}\s+о себе"
    r"|что\s+(?:(?:ты|вы)\s+)?(?:можно|можешь|можете)\s+(?:о себе сказать|сказать о себе)"
    r"|какой\s+(?:ты|вы)\s+человек)[.!?… ]*",
    re.I,
)
_PERSON = re.compile(
    r"(?:(?:ну|а|и|так)[, ]+)*"
    r"(?:кто (?:ты|вы)(?: такой| такие| на самом деле| вообще)?"
    r"|(?:и )?(?:что|кто) (?:ты|вы) за (?:перец|тип|фрукт|человек|птица|кадр))"
    r"[.!?… ]*",
    re.I,
)
_NAME = re.compile(
    r"\b(?:как (?:тебя|вас) зовут|(?:тво[её]|ваше) (?:настоящее )?имя"
    r"|назови(?:те)?\s+(?:(?:сво[её]|ваше|настоящее)\s+){0,2}имя)\b",
    re.I,
)
_EXAMPLE = re.compile(
    r"(?:(?:ну|а|и|так|тогда)[, ]+)*"
    r"(?:например|конкретнее|в каком смысле|можно пример|"
    r"(?:приведи(?:те)?|дай(?:те)?|назови(?:те)?)(?:\s+конкретный)?\s+пример)[.!?… ]*",
    re.I,
)
_FILLER = re.compile(
    r"(?:например\s*[, :]\s*)?(?:я\s+)?(?:"
    r"не знаю\s*,?\s+что (?:рассказать|сказать)"
    r"|(?:действу(?:ю|ем)|поступа(?:ю|ем)) по (?:ситуации|обстоятельствам)"
    r"|(?:вс[её] )?зависит от (?:обстоятельств|ситуации)"
    r"|задачи (?:разные|разного рода)(?:\s*,?\s+в зависимости от обстоятельств)?"
    r"|(?:это\s+)?(?:действительно\s+)?вызывает вопросы"
    r"|(?:ищу способ|стараюсь|пытаюсь) (?:минимизировать риски|добиться (?:нужного|желаемого) результата)"
    r"(?: и (?:минимизировать риски|добиться (?:нужного|желаемого) результата))?)",
    re.I,
)
_PATIENCE = "Я умею ждать. Паузу часто принимают за согласие. Мне так даже удобнее."
_LISTEN = "Даю человеку договорить. Если он ошибается, иногда достаточно не перебивать."


def wants_example(line: str) -> bool:
    return bool(_EXAMPLE.fullmatch(line.strip()))


def empty_answer(answer: str, *, requested_example: bool = False) -> bool:
    parts = [piece.strip() for piece in re.split(r"[.!?…;]+", answer) if piece.strip()]
    return bool(parts) and all(
        _FILLER.fullmatch(piece) or (requested_example and piece.casefold() in
                                      {"не знаю", "не могу сказать", "смотря как", "как получится"})
        for piece in parts
    )


def _profile(line):
    return bool(_INTRO.fullmatch(line) or _PERSON.fullmatch(line))


def reply(line, pairs, *, identity=False):
    if identity and _NAME.search(line):
        return "Имя оставлю при себе. А если я не согласен, вы это услышите."
    if (_PERSON.fullmatch(line) if identity else _INTRO.fullmatch(line)):
        prior = next((answer for user, answer in reversed(pairs[-3:]) if _profile(user)), None)
        if prior:
            return _PATIENCE if prior == _LISTEN else _LISTEN
        return _LISTEN if identity else _PATIENCE
    if identity:
        return None  # Other biography questions still use their original guard.
    if _GREET.fullmatch(line):
        return ("Снова здравствуйте." if any(_GREET.fullmatch(u) for u, _ in pairs[-3:])
                else "Здравствуйте. Давайте без церемоний.")
    if wants_example(line) and pairs and _profile(pairs[-1][0]):
        return ("Допустим, человек дважды рассказывает, как открыл дверь. Во второй раз в рассказе "
                "появляется ключ. Я лучше дам ему закончить.")
    return None
