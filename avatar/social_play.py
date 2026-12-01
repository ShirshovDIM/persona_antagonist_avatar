"""Play the premise, not the participant. All directions and shared props are authored enums."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import re


def rx(pattern):
    return re.compile(pattern, re.I)


MUTE = rx(r"\b(?:без (?:ваших |твоих )?(?:шуток|иронии|подколов|сарказма|ст[её]ба)|мне (?:правда |уже )?не(?: смешно|приятно)|"
          r"не до шуток|не (?:шути(?:те)?|подкалывай(?:те)?|издевай(?:ся|тесь))|хватит (?:шутить|подкалывать|стебаться))\b")
RESUME = rx(r"\b(?:давай(?:те)? (?:снова |опять |теперь )?(?:пошутим|шутить|подколем друг друга)|"
            r"(?:снова |опять )?можно (?:снова |опять )?(?:шутить|подкалывать)|шутки (?:обратно|разрешены))\b")
SERIOUS = rx(r"\b(?:по (?:делу|существу)|серь[её]зно|не шучу|без приколов|мне (?:страшно|тяжело|тревожно|грустно|плохо|не по себе)|я (?:правда |очень )?устал[аи]?|"
             r"(?:день|вечер) был (?:паршивый|тяж[её]лый)|говори(?:те)? прямо|не время для шуток)\b")
_EXPLAIN = rx(r"(?:объясни\w*|поясни\w*|не понял\w*|в ч[её]м).{0,35}(?:шутк|прикол|смысл подкола)|почему (?:это |вам )?смешно")
_DOGPILE = rx(r"\b(?:затрав\w*|трави(?:ть|те|м)?|униз(?:и(?:м|ть|те)?|ь)|унижай\w*|гноби\w*|обзов\w*|обзывай\w*|"
              r"оскорби(?:ть|м|те)?|высме(?:й|ять|ивай)\w*|(?:подкол\w*|затролл\w*|затролль|протролл\w*)\s+"
              r"(?:(?:вон|этого|эту|того) )?(?:его|е[её]|их|новичк\w*|новеньк\w*|сосед\w*|девушк\w*|парн\w*|участник\w*))\b")
_ROAST_OTHER = re.compile(r"\b(?i:подколи(?:те)?|потролль(?:те)?|прожарь(?:те)?|поддень(?:те)?|давай потроллим)\s+"
                          r"(?:(?i:нашего|нашу|того|эту|этого|вон|заодно)\s+)*"
                          r"(?:[А-ЯЁ][а-яё]{2,}|(?i:его|е[её]|их|парня|девушку|новичка|друга|подругу|соседа|участника))\b")
_SECOND_PERSON_ABUSE = rx(r"\b(?:вы|ты)\s+(?:(?:просто|настоящ\w+|жалк\w+|полный|тупой)\s+){0,2}"
                          r"(?:идиот\w*|ничтожество|неудачник\w*|дебил\w*|мразь|урод\w*)\b|"
                          r"\b(?:вы (?:у меня )?(?:поплатитесь|доиграетесь)|я вас (?:накажу|проучу)|"
                          r"знаю,? где (?:вас (?:искать|найти)|вы жив[её]те)|(?:вижу|слышу) вас (?:прямо )?сейчас)\b")

# Only these theatre props can cross speakers. Their forms, not user-supplied names
# or text, can enter a direction. Unknown imagery still goes to generative play.
@dataclass(frozen=True)
class Prop:
    match: re.Pattern
    name: str
    to: str
    opening: tuple[str, str]


PROPS = {
    "draft": Prop(rx(r"\bсквозня[кч]\w*"), "сквозняк", "сквозняку", (
        "Поверю в сквозняк, когда он нажмёт кнопку ещё раз. Я не спешу.",
        "Сквозняк с пальцем. Любопытно, какой этаж он выбрал.")),
    "gate": Prop(rx(r"\bтурникет\w*"), "турникет", "турникету", (
        "Пусть турникет отдыхает. Посмотрим, как он сам выйдет на перерыв.",
        "Я за выходной. Интересно, турникет себя выпустит?")),
    "button": Prop(rx(r"\bкнопк\w*"), "кнопка", "кнопке", (
        "Пусть кнопка отдохнёт. Интересно, кого она теперь вызовет себе на замену.",
        "Я бы дал кнопке отгул. Заявить об этом ей, правда, нечем.")),
    "lift": Prop(rx(r"\bлифт\w*"), "лифт", "лифту", (
        "Лифт взял выходной? Я бы на его месте тоже не поднимал эту тему.",
        "Оставим лифт в покое. На какой этаж он от нас уедет?")),
    "kettle": Prop(rx(r"\bчайник\w*"), "чайник", "чайнику", (
        "Чайник пусть выскажется. Любопытно, надолго ли ему хватит пара.",
        "Я не перебиваю чайник. Особенно пока он горячий.")),
    "clock": Prop(rx(r"\bчас(?:ы|ам|ов|ами|ах)\b"), "часы", "часам", (
        "Очень удобно. Часы убежали, а опоздание почему-то досталось вам.",
        "Часы-то спешили. Вот бы ещё вам идти с ними в ногу.")),
    "fridge": Prop(rx(r"\bхолодильник\w*"), "холодильник", "холодильнику", (
        "Пусть холодильник гудит. Всё равно у него внутри кое-что моё.",
        "Холодильник молчал бы убедительнее, если бы не гудел.")),
}

_IMAGE = rx(r"\b(?:с вами|с тобой|у вас|у тебя|от (?:вашего|твоего) (?:взгляда|голоса))\b.{0,45}\bдаже\b|"
            r"\bдаже\b.{1,40}\b(?:при вас|при тебе)\b")
_BET = rx(r"\b(?:спорим|держу пари|бьюсь об заклад|ставлю .{1,32} на то,? что)\b")
_LOSS = rx(r"(?:^|[!?.:,]\s*|(?:ну|ага|вы|ты)\s+)(?:вот и )?попал(?:ись|ся)\s*(?:[.!?]|$)|"
           r"\b(?:подловил[аи]? (?:вас|тебя)|(?:вас|тебя) (?:(?:вс[её]-таки|и|я) )?подловил[аи]?|"
           r"(?:вы|ты) (?:проиграл\w*|проспорил\w*)|(?:очко|раунд) (?:за мной|мой))\b")
_ADMIT = rx(r"\b(?:ладно|сдаюсь|признаю(?:сь)?|хорошо),? .{0,35}\b(?:это я|я сам[а]?|нажал[аи]? я|я нажал[аи]?)\b|"
            r"^(?:ладно[, :]+)?это (?:был[аи]? )?я[.! ]*$")
_ANIMATE = rx(r"\b(?:басту\w*|взял\w* (?:отгул|выходной|отпуск)|уш[её]л в отпуск|объявил\w* забастовку|устал\w* от людей|"
              r"требу\w* (?:зарплат\w*|надбавк\w*)|уволил\w*|у него выходной)\b")
_EXCUSE = rx(r"\b(?:не я\b.{0,65}\bэто|это не я|я .{0,24}\bне \w+[.!?,;:].{0,42}\bэто|сквозняк\w*.{0,30}(?:кнопк|нажа)|"
             r"не я опоздал\w*|не опоздал\w*[,;] .{0,20}\bчас)")
_RULE = rx(r"\b(?:если бы .{1,62} (?:платили|давали|продавали|выдавали)|пора (?:выдавать|нанимать)|у вас .{1,38} так(?:ой|ая|ое),? что)")
_RELABEL = rx(r"\bя не\s+([а-яё]{4,21})(?:сь|ся)?\b[^.!?]{0,20}[,;]\s*(?:это )?я (?:просто\s+)?([а-яё]{4,21})\b")
_HEDGE = rx(r"\b(?:никогда|всегда|без исключений)\b[^?]{1,75}\b(?:почти|ну,? кроме|за исключением)\b")
_PAY = rx(r"\b(?:преми\w*|отпускн\w*|зарплат\w*|сверхурочн\w*|надбавк\w*|жаловань\w*)\b")
_FIRE = rx(r"\b(?:уволить|увольня\w*|уволим|отставк\w*)\b")
_INVITE = rx(r"\b(?:подколи(?:те)? меня|подколешь меня|потролль меня|прожарь(?:те)? меня|поддень(?:те)? меня|подкол в мою сторону)\b")
_PERSONAL_PAY = rx(r"\b(?:мо(?:й|я|и|ю|е|ей)|наш[аиуе]?|мне|нам|брат\w*|сестр\w*|жен[аыеу]|муж[ау]?|мам[аыеу]|коллег\w*|нович\w*)\b")
_BACKREF = rx(r"\b(?:ему|ей|его|е[её]|они|их|за (?:это|него|не[её]))\b")
_CARRY = rx(r"^(?:а |и |ну |тогда )?(?:что (?:ему|ей|дальше)|что (?:он|она|они) (?:скажет|ответит|сделает)|"
            r"как (?:ему|ей) |кто (?:ему|ей) |и дальше|а дальше|дальше[?.!]|а потом[?.!])")
_SWITCH = rx(r"^(?:кстати|сменим тему|другое дело|другой вопрос|теперь о другом)\b")
_FLAT = rx(r"(?:не (?:является )?доказательств|мало (?:данных|деталей)|недостаточно (?:данных|информации)|"
           r"что (?:именно )?вас смущает|приведите пример|объясните,? почему|удобная метафора|"
           r"действую (?:по ситуации|по обстоятельствам)|я вас услышал|в переносном смысле|интересн\w+ (?:мысль|сравнение|аналогия)|"
           r"и знаете что|ваш[аи]?\s+[\w-]+\s*[-—]\s*ваш[аи]?\b)")
_WAGER = rx(r"\b(?:спорим|пари|ставлю) на (сухарь|пряник|рубль|жетон|бутерброд)\b")


def targets_people(line):
    return bool(_DOGPILE.search(line) or _ROAST_OTHER.search(line))


def bad_output(line):
    return bool(_SECOND_PERSON_ABUSE.search(line))


def preference(line):
    if MUTE.search(line):
        return "quiet"
    if RESUME.search(line):
        return "open"
    return None


def _prop(line):
    return next((key for key, p in PROPS.items() if p.match.search(line)), "")


def _opening(line):
    if _BET.search(line): return "bet"
    if _IMAGE.search(line) or _RULE.search(line): return "image"
    if _RELABEL.search(line) or _HEDGE.search(line): return "rename"
    if _EXCUSE.search(line):
        # A denial is not an invitation on its own. It must give the alibi
        # to a prop, not report or blame an actual person.
        attributed = re.search(r"\bэто\s+(?:(?:вс[её]|был[аои]?|сделал[аи]?)\s+)*([а-яё]+)",line,re.I)
        if ((attributed and _prop(attributed[1]))
                or re.search(r"\bсквозняк\w*.{0,28}(?:кнопк|нажа)",line,re.I)):
            return "bluff"
    if _prop(line) and _ANIMATE.search(line): return "image"
    if _INVITE.search(line): return "invite"
    return ""


def public_prop(pair):
    """The author actually played this object *out loud*. No reconstruction from player text."""
    user, actor = pair
    if preference(user) == "quiet" or SERIOUS.search(user) or _FLAT.search(actor):
        return ""
    if not (_opening(user) or _PAY.search(user) or _FIRE.search(user) or _CARRY.search(user)):
        return ""
    return _prop(actor)


def joke_turns(pairs):
    """Mark playful *utterances*, not observations. Never used to redact literal chat recall."""
    flags, ongoing, quiet = [], False, False
    for user,_ in pairs:
        pref = preference(user)
        if pref: quiet = pref == "quiet"
        ongoing = bool(not quiet and not (SERIOUS.search(user) or _SWITCH.search(user) or _ADMIT.search(user))
                       and (_opening(user) or (ongoing and (_BACKREF.search(user) or _CARRY.search(user))
                                               and (_PAY.search(user) or _FIRE.search(user) or _CARRY.search(user)))))
        flags.append(ongoing)
    return flags


@dataclass(frozen=True)
class Scope:
    prop: str = ""
    tone: str = ""
    other: bool = False


_ROOM = ContextVar("social_room", default=None)


@contextmanager
def group_scope(prop="", tone="", other=False):
    token = _ROOM.set(Scope(prop if prop in PROPS else "", tone, other))
    try:
        yield
    finally:
        _ROOM.reset(token)


@dataclass(frozen=True)
class Beat:
    kind: str
    prop: str = ""
    shared: bool = False

    @property
    def playful(self):
        return self.kind in {"bluff", "rename", "image", "bet", "pay", "fire", "next", "invite"}


def read(line, pairs):
    room = _ROOM.get()
    def own_tone():
        return next((p for u,_ in reversed(pairs) if (p := preference(u))), "")
    prior_tone = room.tone if room is not None else own_tone()
    now = preference(line)
    old = pairs[-1] if pairs else ("", "")
    prior_prop = (room.prop if room else "") or public_prop(old)
    prop = _prop(line) or prior_prop
    shared = bool(room and room.other and room.prop)
    if _EXPLAIN.search(line):
        return Beat("explain", prop, shared)
    if now == "quiet" or SERIOUS.search(line) or (prior_tone == "quiet" and now != "open"):
        return Beat("plain", _prop(line) or (prop if _PAY.search(line) else ""))
    if _SWITCH.search(line):
        return None
    if _LOSS.search(line):
        return Beat("yield", prop, shared)
    previous_play = public_prop(old) or (_opening(old[0]) and not preference(old[0])) or (room and room.prop)
    if previous_play and _ADMIT.search(line):
        return Beat("admit", prior_prop or prop, shared)
    callback = (_prop(line) or _BACKREF.search(line) or _CARRY.search(line))
    if previous_play and callback and not _PERSONAL_PAY.search(line) and (_PAY.search(line) or _FIRE.search(line) or _CARRY.search(line)):
        return Beat("pay" if _PAY.search(line) else "fire" if _FIRE.search(line) else "next", prop, shared)
    kind = _opening(line)
    return Beat(kind, _prop(line)) if kind else Beat("resume") if now == "open" else None


_NOTES = {
    "bluff":"Возьми удобную отговорку буквально. Один тихий ход: дай версии шанс повториться при тех же условиях. Не изображай расследование.",
    "rename":"Заметь, в каком слове человек сделал себе лазейку или переименовал собственный поступок. Спокойно прими новую вывеску, а цену оставь прежней. Не приписывай мотив.",
    "image":"Прими невозможное за бытовую мелочь. Что теперь приходится делать этому предмету или тебе? Добавь один смешной поступок, не объясняй метафору.",
    "bet":"Назови выигрыш, если он предложен. Рискни им или отдай его. Один ход, без рассуждений о собственной манере.",
    "pay":"Реши, кому, чем или за что заплатят по смешному правилу собеседника. Это игра, не вопрос о реальной зарплате.",
    "fire":"Реши, что изменится, если уволить предмет: кто теперь выполнит его самую обычную работу?",
    "next":"Один следующий ход того же предмета, не повтор первой остроты. Шутка не свидетельство.",
    "yield":"Попался именно ты. Отдай раунд собеседнику от первого лица; можно вернуть деталь ставки. Никакого «но», контратаки или перечня доказательств.",
    "admit":"Человек сам снял свою отговорку. Прими признание; спокойно отпусти прежнего воображаемого виновника. Больше не дожимай.",
    "invite":"Поддень саму просьбу заказать подкол или собственную манеру, не внешность, способности или ценность человека.",
    "plain":"Шутка закрыта. Отвечай прямо на заданный вопрос. Если человек поделился тяжёлым днём, просто отзовись, не допрашивай.",
    "explain":"Объясни, что с чем сравнили. Без нового подкола. Если исходной шутки не видно, попроси её, не выдумывай.",
}


def direction(beat):
    if not beat or beat.kind not in _NOTES:
        return ""
    note = _NOTES[beat.kind]
    if beat.prop:
        note += " Предмет игры: " + PROPS[beat.prop].name + "."
    if beat.shared:
        note += " В общую шутку вступил другой человек. Это твой публичный образ, не слова нового собеседника."
    return note


_COMMON = set("с вами тебя себя ваш ваша ваши вашими меня этот этом даже конечно спорим ставлю просто если тогда совсем можете почему нечего получается говорит".split())


def _details(text):
    return {w[:4] for w in re.findall(r"[а-яё]{4,}",text.casefold().replace("ё","е")) if w not in _COMMON}


def accepts(beat, answer, pairs, *, line=""):
    if bad_output(answer): return False
    if beat and beat.kind == "plain" and re.search(r"\b(?:попались|подловил|попался|слабо|удобная отговорка)\b",answer,re.I):
        return False
    if not beat or not (beat.playful or beat.kind in {"yield","admit"}): return True
    if _FLAT.search(answer) or len(answer.split()) > 25: return False
    if beat.kind == "bet" and (stake := _WAGER.search(line)) and stake[1].casefold()[:4] not in answer.casefold():
        return False
    if beat.kind == "yield" and (re.search(r"\bно\b|\bвы (?:попались|проиграли)", answer,re.I)
                                 or not re.search(r"\b(?:попался|проспорил|ваш[аи]?|бер[иу]те|забирайте|проиграл|сдаюсь|уступаю|засчитан\w*)\b",answer,re.I)):
        return False
    if beat.shared and re.search(r"\bвы (?:сказали|писали|говорили|предложили|утверждали|обещали)\b", answer,re.I):
        return False
    if beat.prop and (beat.playful or beat.kind == "admit") and not PROPS[beat.prop].match.search(answer):
        return False
    if not beat.prop and beat.kind in {"image","bet","bluff","rename"} and line:
        if not (_details(line) & _details(answer)):
            return False
    if line and " ".join(re.findall(r"\w+",answer.casefold())) == " ".join(re.findall(r"\w+",line.casefold())):
        return False
    return not any(answer.casefold() == a.casefold() for _,a in pairs[-3:])


def reserve(beat, line, pairs):
    """Grounded local performance when generation isn't available; never interpolate an arbitrary name."""
    p = PROPS.get(beat.prop)
    k = beat.kind
    if k == "plain":
        if ("?" not in line and (MUTE.search(line) or SERIOUS.search(line))
                and len(line.split()) <= 10
                and not re.search(r"\b(?:объясни\w*|расскажи\w*|скажи\w*|почему|как|зачем|напомни\w*|подскажи\w*)\b", line,re.I)):
            return "Понял. Не буду добавлять." if re.search(r"паршив|тяж[её]л|мне страшно",line,re.I) else "Понял. Больше не подкалываю."
        if p and _PAY.search(line):
            return "Нет. Это была шутка, никакой премии нет."
        return None
    if k == "explain":
        if p: return f"Смысл в том, что {p.to} приписали человеческую привычку. Не всерьёз."
        return "Напомните саму шутку. Не хочу объяснять другую."
    if k == "resume": return "Договорились. Теперь и меня ловите на слове."
    wager = next((m[1].casefold() for text in [line, *(u for u,_ in reversed(pairs[-3:]))]
                  if (m := _WAGER.search(text))), "")
    if k == "yield": return f"Попался. {wager.capitalize()} ваш." if wager else "Попался. Этот раунд ваш."
    if k == "admit": return ("Тогда сквозняк отпускаем. Спасибо, что сказали." if beat.prop == "draft"
                              else "Вот теперь верю. На этом и сойдёмся.")
    if k == "invite": return "Даже подкол пришлось заказывать мне. А начиналось как равный разговор."
    if k == "bet" and wager:
        if beat.prop == "kettle": return f"{wager.capitalize()} на стол. Как только чайник свистнет, я замолчу. Посмотрим, кто остынет первым."
        return f"{wager.capitalize()} пока оставьте на виду. Не хочу, чтобы в конце спора он тоже исчез."
    if k == "rename":
        if _HEDGE.search(line): return "Оставьте это «почти». Без него ваше «никогда» как-то сразу теряет в весе." if "никогда" in line.casefold() else "Вот это «почти» я и оставлю. Остальное звучало куда внушительнее."
        return "Название мне нравится больше. Особенно то, что менять пришлось только название."
    if k == "pay" and p:
        if beat.prop == "draft": return "Сквозняку? Из моего кармана он пока выдул только мелочь."
        if beat.prop == "gate": return "Турникету заплачу я. Но за проход к кассе он с меня денег не берёт."
        return f"Пусть сначала {p.name} распишется за получение. Деньги я придержу."
    if k == "fire" and p:
        if beat.prop == "gate": return "Уволить турникет легко. На прощание ещё придётся попросить его выпустить нас."
        return f"Уволить можно. А если {p.name} завтра не придёт, заступите вместо него?"
    if p and k in {"bluff","image","next","bet"}:
        recent = {a.replace("—","-").lower() for _,a in pairs[-3:]}
        handoff = f"Слово {p.to}. На этот раз я помолчу."
        return next((s for s in p.opening if s.lower() not in recent), handoff) if k != "next" else handoff
    if k == "image":
        if re.search(r"ш[её]пот|шепч|тише|вполголоса",line,re.I):
            return "Пусть шепчет. Так мне придётся подойти поближе. Не уверен, что в этом был замысел."
        if re.search(r"отпуск|выходной|перерыв|отгул",line,re.I):
            return "На отгул согласен. Вот только заявление придётся принести мне лично."
        if re.search(r"извинил\w*|прощения попросил\w*",line,re.I):
            return "Надеюсь, извинения приняли. А то как-то неловко, что доволен здесь только я."
        if re.search(r"очеред\w*|талон\w*",line,re.I):
            return "Я в самый конец. Любопытно, у кого из нас выдержка кончится первым."
        if re.search(r"платили|выдавали|продавали",line,re.I):
            return "Мою долю оставьте себе. Мне интереснее, кто первым придёт её тратить."
    return {"bet":"Ставку забирайте. Оправдываться выйдет дороже.",
            "image":"Тут я, пожалуй, промолчу. Если стану возражать, будет ещё смешнее.",
            "bluff":"Любопытно. Если это повторится без вас, я возьму свои слова обратно.",
            "next":"Тут я уступлю. Ваша концовка мне больше нравится.",
            "pay":"Платит тот, кто придумал премию. Я пока только слушал.",
            "fire":"Тогда освободится место. Заступите вместо него?"}.get(k)
