"""Short anaphoric follow-ups to a sourced piece of False Bottom history.

Use the last sourced answer in the active thread of conversation. A personally
narrated scene, an unrelated turn, and another chat are not world-history sources.
"""
import re


def _norm(text):
    return " ".join(text.casefold().replace("ё","е").split()).strip(" .,!?:;…—–-")


_WHEN = re.compile(r"(?:(?:а|и|так) )?(?:когда(?: (?:именно|это|же|тогда|произошло|случилось|было)){0,4}|"
                   r"(?:в каком году|в каком это было году|в каком же году|в каком это году|какой это был год)"
                   r"(?: (?:именно|это|они|сюда|прилетели|тогда|произошло|было)){0,4})")
_LATER = re.compile(r"(?:(?:а|и|ну и) )?(?:(?:что|как) (?:же )?(?:было |случилось |произошло )?"
                    r"(?:дальше|потом|затем|после(?: этого| высадки| прилета)?)"
                    r"(?: (?:было|случилось|произошло))?|(?:дальше|а потом))")
_EARLIER = re.compile(r"(?:(?:а|и) )?(?:что (?:было )?(?:до (?:этого|раскола)|сначала)"
                      r"(?: было)?|с чего (?:все )?началось)")
_CONFLICT = re.compile(r"(?:(?:а|и) )?(?:за что они (?:спорили|боролись|воевали)|"
                       r"что они (?:делили|не поделили)|из-за чего(?: (?:именно|они|рассорились|поссорились|поругались)){0,4})")
_BEFORE = re.compile(r"(?:(?:а|и) )?(?:до них (?:тут |здесь )?(?:кто[- ]то |кто[- ]нибудь |кто )?"
                     r"(?:жил|обитал)|кто (?:тут |здесь )?жил до них|кто жил здесь до них)")
_NO_DATE = "Точного года я не знаю."
_AFTER = "Что случилось сразу после раскола, я не знаю."


def reply(line, pairs, cards):
    if not pairs or not cards:
        return None
    facts = {card["id"]:card["fact"] for card in cards if card.get("status")=="world_core"}
    known = None
    for user, actor in reversed(pairs[-3:]):
        previous = _norm(actor)
        known = next((key for key,value in facts.items() if _norm(value)==previous), None)
        if known: break
        if (_WHEN.fullmatch(_norm(user)) and previous==_norm(_NO_DATE)) or _norm(user) in {"ясно","понятно","спасибо","хорошо"}:
            continue
        break
    if known is None:
        return None
    query = _norm(line)
    if _WHEN.fullmatch(query): return _NO_DATE
    if _BEFORE.fullmatch(query): return facts.get("occupants")
    if _CONFLICT.fullmatch(query): return facts.get("fracture")
    if _LATER.fullmatch(query):
        if known == "fracture": return _AFTER
        return facts.get("fracture" if known == "alien_world" else "alien_world")
    if _EARLIER.fullmatch(query):
        return facts.get("alien_world" if known == "fracture" else "occupants")
    return None
