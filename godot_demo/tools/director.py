"""Opt-in, loopback-only bridge from Godot game-state enums to two AI Studio models."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time
from typing import Callable


if __package__:
    from . import strategy_contract as strategy
else:
    import strategy_contract as strategy


PROJECT = Path(__file__).resolve().parents[1]
HOST = "ai.api.cloud.yandex.net"
API_PATH = "/v1/responses"
MODELS = {"antagonist": "aliceai-llm-flash", "crowd": "deepseek-v4.1-flash"}
ACTIONS = {
    "antagonist": ("watch", "shadow", "challenge", "inspect", "yield"),
    "crowd": ("flow", "pause", "part", "cluster", "disperse"),
}
CHOICES = {
    "role": tuple(MODELS),
    "profile": ("cold", "irony", "proof"),
    "phase": ("approach", "evidence", "crossing"),
    "event": ("entered", "spotted", "clue", "panel", "bypass", "near_crowd", "sprinting"),
    "zone": ("entry", "avenue", "court", "service", "exit"),
    "route": ("none", "court", "service"),
}
FIELDS = CHOICES.keys() | {"near_count", "sprinting", "has_clue"}
TOTAL_BUDGET = 20
ROLE_BUDGET = 12
STATE_BYTES = 1024
REPLY_BYTES = 64 * 1024
NETWORK_TIMEOUT = 9

_PROFILE = {
    "cold": "Невозмутимый наблюдатель. Предпочитай дистанцию, не устраивай сцену без повода.",
    "irony": "Сухо ироничный. Заметить игрока или увидеть открытый щиток — повод выйти навстречу, без угроз.",
    "proof": "Доказательный. Полученную запись встречай проверкой, подтверждённый результат — отходом.",
}
_ANTAGONIST = (
    "Ты выбираешь физический ход Антагониста в вымышленном районе False Bottom. "
    "entered: игрок вошёл; spotted: замечен визуально; clue: взял запись; panel: замкнул панель; "
    "bypass: пошёл через служебный двор. Смотри на событие и фазу, не выдумывай прошлое и мотивы. "
    "Не застывай в одной реакции: если игрок уже что-то сделал, выбери конкретный ответ на поступок. "
)
_ANTAGONIST_ACTIONS = {
    "watch": "держать позицию и наблюдать",
    "shadow": "следовать на дистанции",
    "challenge": "выйти навстречу и окликнуть, не лишая игрока альтернативного пути",
    "inspect": "подойти и проверить известную запись или щиток",
    "yield": "снять давление и отойти",
}
_CROWD = (
    "Выбираешь одно совместное поведение ближайших прохожих в вымышленном городском квартале. "
    "flow: идут по своим маршрутам; pause: ненадолго останавливаются; part: расходятся с дорожки; "
    "cluster: собираются у заметного события, оставляя проход; disperse: размыкают группу и уходят. "
    "Мимо идущего обычно пропускают спокойно; на быстрый бег среди людей дают проход; "
    "на щелчок щитка можно посмотреть, а затем разойтись. Учитывай счётчик людей и текущую улицу. "
    "У прохожих нет доступа к чужому замыслу или личным данным. "
)


class DecisionError(Exception):
    """Safe categories only; no external content or credentials in an error."""

    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.code = code
        self.status = status


def validate_state(state: object) -> dict:
    if type(state) is dict and "version" in state:
        if not (strategy.valid_pursuit(state) if state.get("version") == 3 else strategy.valid(state)):
            raise DecisionError("invalid-state", 400)
        return state
    if (
        type(state) is not dict or state.keys() != FIELDS
        or any(type(state[key]) is not str or state[key] not in options for key, options in CHOICES.items())
        or type(state["near_count"]) is not int or not 0 <= state["near_count"] <= 12
        or any(type(state[key]) is not bool for key in ("sprinting", "has_clue"))
    ):
        raise DecisionError("invalid-state", 400)
    return state


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for name, value in pairs:
        if name in result:
            raise ValueError
        result[name] = value
    return result


def _decode_state(body: bytes) -> dict:
    try:
        return validate_state(json.loads(body.decode("utf-8"), object_pairs_hook=_unique_pairs))
    except (ValueError, RecursionError):
        raise DecisionError("invalid-state", 400) from None


def _allowed_actions(state: dict) -> tuple[str, ...]:
    if state.get("version") in (2,3):
        return tuple(state["choices"])
    if state["role"] == "crowd":
        return ACTIONS["crowd"]
    base = ("watch", "shadow")
    if state["event"] == "entered":
        return base
    profile = state["profile"]
    if not state["has_clue"]:
        return (*base, "challenge") if profile == "irony" and state["event"] == "spotted" else base
    if profile == "irony" or (profile == "cold" and state["phase"] == "evidence" and state["zone"] == "court"):
        base = (*base, "challenge")
    base = (*base, "inspect")
    return (*base, "yield") if state["phase"] == "crossing" else base


def _request_body(folder_id: str, state: dict, offered: tuple[str, ...]) -> dict:
    role = state["role"]
    visible = {k: v for k, v in state.items() if k != "role"}
    if state.get("version") == 3:
        notes, visible = strategy.describe_pursuit(state)
    elif state.get("version") == 2:
        notes, visible = strategy.describe(state)
    elif role == "antagonist":
        moves = "; ".join(f"{action}: {_ANTAGONIST_ACTIONS[action]}" for action in offered)
        notes = _ANTAGONIST + _PROFILE[state["profile"]] + f" Возможные ходы: {moves}. "
    else:
        # A civilian decision does not inherit the antagonist's persona or private clue.
        visible = {k: v for k, v in visible.items() if k not in ("profile", "has_clue")}
        notes = _CROWD
    instructions = notes + "Ответ — ровно один токен без пунктуации или пояснений: " + ", ".join(offered)
    request = {
        "model": f"gpt://{folder_id}/{MODELS[role]}",
        "instructions": instructions,
        "input": json.dumps(visible, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
        "temperature": 0.2,
        "max_output_tokens": 48 if role == "antagonist" else 384,
        "store": False,
        "stream": False,
        "truncation": "disabled",
    }
    if role == "crowd":
        request["reasoning"] = {"effort": "low"}
    return request


def _read_key(key_file: Path) -> str:
    try:
        if not key_file.is_absolute() or key_file.resolve().is_relative_to(PROJECT.parent) or not key_file.is_file():
            raise ValueError
        with key_file.open("rb") as handle:
            raw = handle.read(4097)
        if len(raw) > 4096:
            raise ValueError
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        key = raw.decode(encoding).strip()
        if not re.fullmatch(r"[A-Za-z0-9_.=-]{12,256}", key, re.ASCII):
            raise ValueError
        return key
    except (OSError, ValueError):
        raise DecisionError("use-readable-absolute-key-file-outside-repository", 400) from None


def _cloud_reply(request: dict, headers: dict[str, str]) -> object:
    payload = json.dumps(request, ensure_ascii=False).encode("utf-8")
    try:
        # Fixed TLS host and path; no redirects, proxies, SDK, tools or retries.
        with closing(http.client.HTTPSConnection(HOST, 443, timeout=NETWORK_TIMEOUT)) as connection:
            connection.request("POST", API_PATH, body=payload, headers=headers)
            with connection.getresponse() as response:
                if response.status in (401, 403):
                    raise DecisionError(f"cloud-access-{response.status}", 503)
                if response.status != 200:
                    raise DecisionError(f"cloud-http-{response.status}", 502)
                reply = response.read(REPLY_BYTES + 1)
    except (OSError, http.client.HTTPException):
        raise DecisionError("cloud-connection-failed", 503) from None
    if len(reply) > REPLY_BYTES:
        raise DecisionError("cloud-response-too-large", 502)
    try:
        return json.loads(reply)
    except (ValueError, RecursionError):
        raise DecisionError("cloud-invalid-json", 502) from None


def _extract_action(reply: object, offered: tuple[str, ...]) -> str:
    if not isinstance(reply, dict) or reply.get("status") != "completed" or reply.get("error"):
        details = reply.get("incomplete_details") if isinstance(reply, dict) else None
        code = "cloud-token-limit" if isinstance(details, dict) and details.get("reason") == "max_output_tokens" else "cloud-incomplete"
        raise DecisionError(code, 502)
    output = reply.get("output")
    if not isinstance(output, list) or any(
        not isinstance(item, dict) or item.get("type") not in ("message", "reasoning") for item in output
    ):
        raise DecisionError("cloud-invalid-output", 502)
    messages = [item for item in output if item["type"] == "message"]
    if len(messages) != 1 or messages[0].get("role") != "assistant" or messages[0].get("status", "completed") != "completed":
        raise DecisionError("cloud-invalid-output", 502)
    parts = messages[0].get("content")
    if (
        not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], dict)
        or parts[0].get("type") != "output_text" or not isinstance(parts[0].get("text"), str)
    ):
        raise DecisionError("cloud-invalid-output", 502)
    action = parts[0]["text"].strip()
    if action not in offered:
        raise DecisionError("cloud-invalid-action", 502)
    return action


class Director:
    def __init__(
        self, folder_id: str, key: str, transport: Callable[[dict, dict], object] = _cloud_reply,
        *, total_budget: int = TOTAL_BUDGET, role_budget: int = ROLE_BUDGET,
    ):
        if not re.fullmatch(r"[a-z0-9]{8,64}", folder_id):
            raise DecisionError("invalid-folder-id", 400)
        self._folder_id = folder_id
        self._headers = {
            "Authorization": f"Api-Key {key}",
            "OpenAI-Project": folder_id,
            "Content-Type": "application/json",
            "x-data-logging-enabled": "false",
        }
        self._transport = transport
        self._total_budget = total_budget
        self._role_budget = role_budget
        self._attempted = dict.fromkeys(MODELS, 0)
        self._busy: set[str] = set()
        self._disabled: set[str] = set()
        self._lock = threading.Lock()

    def attempts(self) -> dict[str, int]:
        with self._lock:
            return dict(self._attempted)

    def decide(self, state: object) -> dict[str, str]:
        state = validate_state(state)
        role = state["role"]
        offered = _allowed_actions(state)
        with self._lock:
            if role in self._disabled:
                raise DecisionError("cloud-access-disabled", 503)
            if role in self._busy:
                raise DecisionError("role-busy", 429)
            if self._attempted[role] >= self._role_budget or sum(self._attempted.values()) >= self._total_budget:
                raise DecisionError("session-budget-exhausted", 429)
            self._busy.add(role)
            # Failed and timed-out requests may still cost money.
            self._attempted[role] += 1
        try:
            reply = self._transport(_request_body(self._folder_id, state, offered), self._headers)
            return {"action": _extract_action(reply, offered), "model": MODELS[role]}
        except DecisionError as exc:
            if exc.code in ("cloud-access-401", "cloud-access-403"):
                with self._lock:
                    self._disabled.add(role)
            raise
        finally:
            with self._lock:
                self._busy.discard(role)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, director: Director, token: str):
        self.director = director
        self.authorization = b"Bearer " + token.encode("ascii")
        super().__init__(("127.0.0.1", 0), _Handler)
        self.host_header = f"127.0.0.1:{self.server_port}"

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(NETWORK_TIMEOUT + 1)
        return sock, address

    def handle_error(self, _request, _client_address):
        # A timed-out client can disappear before the model completes.
        pass


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _reply(self, status: int, result: dict):
        data = json.dumps(result, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            if self.path != "/decide":
                raise DecisionError("not-found", 404)
            if self.headers.get_all("Host") != [self.server.host_header] or self.headers.get_all("Origin") is not None:
                raise DecisionError("same-machine-client-only", 403)
            credentials = self.headers.get_all("Authorization") or []
            if len(credentials) != 1 or not hmac.compare_digest(
                credentials[0].encode("latin-1"), self.server.authorization,
            ):
                raise DecisionError("unauthorized", 401)
            if self.headers.get_all("Transfer-Encoding") is not None or self.headers.get_all("Content-Type") != ["application/json"]:
                raise DecisionError("expected-json", 415)
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,5}", lengths[0]):
                raise DecisionError("invalid-length", 400)
            length = int(lengths[0])
            if not 1 <= length <= STATE_BYTES:
                raise DecisionError("invalid-length", 413)
            body = self.rfile.read(length)
            if len(body) != length:
                raise DecisionError("invalid-length", 400)
            result = self.server.director.decide(_decode_state(body))
        except DecisionError as exc:
            self._reply(exc.status, {"error": exc.code})
            return
        self._reply(200, result)


@contextmanager
def _bridge(director: Director):
    token = secrets.token_urlsafe(32)
    with _Server(director, token) as server:
        serving = threading.Thread(target=server.serve_forever, name="godot-demo-director", daemon=True)
        serving.start()
        try:
            yield f"http://{server.host_header}/decide", token
        finally:
            server.shutdown()
            serving.join()


def _probe(director: Director) -> int:
    failed = False
    for role in MODELS:
        state = {
            "version": 2, "role": role, "profile": "proof" if role == "antagonist" else "public",
            "mission": "witness", "stage": 0, "event": "initiative" if role == "antagonist" else "signal",
            "zone": "court", "near_count": 3, "sprinting": False, "seen": False,
            "choices": ["read_meter", "read_book"] if role == "antagonist" else ["cluster", "pause"],
            "preferred": "read_book" if role == "antagonist" else "pause",
        }
        if role == "antagonist":
            state.update(travel={"read_meter":"short", "read_book":"long"}, last_public_use="none")
        started = time.monotonic()
        try:
            result = director.decide(state)
        except DecisionError as exc:
            print(f"{role} {MODELS[role]} unavailable: {exc.code}", file=sys.stderr)
            failed = True
        else:
            print(f"{role} {result['model']} -> {result['action']} ({time.monotonic() - started:.2f}s)")
    return int(failed)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("play", "probe"):
        sub = subs.add_parser(name)
        sub.add_argument("--folder-id", required=True)
        sub.add_argument("--key-file", type=Path, required=True)
        if name == "play":
            sub.add_argument("--godot", type=Path, required=True)
    extra = []
    if "--" in argv:
        divider = argv.index("--")
        extra, argv = argv[divider + 1:], argv[:divider]
    args = parser.parse_args(argv)
    if extra and args.command != "play":
        parser.error("Godot arguments are only supported by play")
    try:
        if args.command == "play" and (not args.godot.is_absolute() or not args.godot.is_file()):
            raise DecisionError("use-absolute-godot-executable", 400)
        director = Director(args.folder_id, _read_key(args.key_file))
        if args.command == "probe":
            return _probe(director)
        with _bridge(director) as (url, token):
            env = os.environ.copy()
            env.update(FB_DEMO_DIRECTOR_URL=url, FB_DEMO_DIRECTOR_TOKEN=token)
            print("Live director: " + ", ".join(MODELS.values()) + f"; at most {TOTAL_BUDGET} calls per session.", flush=True)
            game = subprocess.run([str(args.godot), "--path", str(PROJECT), *extra], cwd=PROJECT, env=env, check=False)
        print("Attempts: " + ", ".join(f"{role}={n}" for role, n in director.attempts().items()))
        return game.returncode
    except DecisionError as exc:
        print(f"Director: {exc.code}", file=sys.stderr)
        return 2
    except OSError:
        print("Director: could not start local bridge or Godot", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
