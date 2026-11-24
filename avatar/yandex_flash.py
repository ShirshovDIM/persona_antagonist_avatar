"""The opt-in text provider, using the stateless Yandex AI Studio Responses API."""
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
import http.client
import json
from pathlib import Path
import re


_HOST = "ai.api.cloud.yandex.net"
_ENDPOINT = "/v1/responses"
_MODEL = "aliceai-llm-flash"
_MAX_REPLY_BYTES = 256 * 1024
_MAX_REQUEST_BYTES = 64 * 1024
_MAX_CALLS = 40
_TIMEOUT = 14


@dataclass(frozen=True, slots=True)
class FlashUsage:
    input_tokens: int
    output_tokens: int


class FlashError(RuntimeError):
    """An operator-facing category, never an exception with provider data."""


@dataclass(frozen=True, slots=True)
class FlashConfig:
    folder_id: str
    key_file: Path
    request_limit: int = _MAX_CALLS

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9]{8,64}", self.folder_id):
            raise FlashError("invalid-folder-id")
        if not self.key_file.is_absolute():
            raise FlashError("key-file-must-be-absolute")
        if type(self.request_limit) is not int or not 1 <= self.request_limit <= _MAX_CALLS:
            raise FlashError("invalid-request-limit")


def _read_key(path: Path) -> str:
    try:
        if not path.is_file():
            raise OSError
        with path.open("rb") as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        secret = raw.decode(encoding).strip()
        if not re.fullmatch(r"[A-Za-z0-9_.=-]{12,256}", secret):
            raise ValueError
    except (OSError, ValueError):
        raise FlashError("unusable-ai-studio-key-file") from None
    return secret


class FlashProvider:
    """One optional provider instance per private pilot or synthetic probe."""

    def __init__(self, config: FlashConfig):
        self._api_key = _read_key(config.key_file)
        self._config = config
        self._attempts = 0
        self._access_error = None
        self.last_usage: FlashUsage | None = None

    def complete(self, messages: Sequence[dict[str, str]]) -> str:
        self.last_usage = None
        if self._access_error:
            raise FlashError(self._access_error)
        if self._attempts >= self._config.request_limit:
            raise FlashError("flash-budget-exhausted")
        if not 2 <= len(messages) <= 34 or any(
            not isinstance(m, dict) or m.keys() != {"role", "content"}
            or m["role"] not in (("system",) if i == 0 else ("user", "assistant"))
            or not isinstance(m["content"], str)
            for i, m in enumerate(messages)
        ) or messages[-1]["role"] != "user":
            raise FlashError("invalid-flash-input")
        payload = json.dumps({
            "model": f"gpt://{self._config.folder_id}/{_MODEL}",
            "instructions": messages[0]["content"],
            "input": list(messages[1:]),
            "temperature": 0.3,
            "max_output_tokens": 300,
            "truncation": "disabled",
            "store": False,
            "stream": False,
        }, ensure_ascii=False).encode("utf-8")
        if len(payload) > _MAX_REQUEST_BYTES:
            raise FlashError("flash-input-too-large")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Api-Key {self._api_key}",
            "OpenAI-Project": self._config.folder_id,
            "x-data-logging-enabled": "false",
        }
        # A timeout can still be billable. Count attempts before I/O; never retry.
        self._attempts += 1
        try:
            with closing(http.client.HTTPSConnection(_HOST, 443, timeout=_TIMEOUT)) as conn:
                conn.request("POST", _ENDPOINT, body=payload, headers=headers)
                with conn.getresponse() as response:
                    if response.status != 200:
                        reason = f"flash-http-{response.status}"
                        if response.status in (401, 403):
                            self._access_error = reason  # Do not keep sending text with denied credentials.
                        raise FlashError(reason)
                    raw = response.read(_MAX_REPLY_BYTES + 1)
        except (OSError, http.client.HTTPException):
            raise FlashError("flash-connection-failed") from None
        if len(raw) > _MAX_REPLY_BYTES:
            raise FlashError("flash-response-too-large")
        try:
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError
            usage = result.get("usage")
            if isinstance(usage, dict):
                counts = (usage.get("input_tokens"), usage.get("output_tokens"))
                if all(type(n) is int and n >= 0 for n in counts):
                    self.last_usage = FlashUsage(*counts)
            return _assistant_text(result)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise FlashError("invalid-flash-response") from None


def _assistant_text(result):
    if result["status"] != "completed":
        details = result.get("incomplete_details")
        if isinstance(details, dict) and details.get("reason") == "max_output_tokens":
            raise FlashError("flash-token-limit")
        raise FlashError("flash-no-complete-answer")
    output = result["output"]
    if not isinstance(output, list) or any(
        not isinstance(item, dict) or item.get("type") not in ("message", "reasoning") for item in output
    ):
        raise FlashError("invalid-flash-response")
    message = next((item for item in reversed(output) if item["type"] == "message"), None)
    if (message is None or message.get("role") != "assistant"
            or message.get("status", "completed") != "completed"):
        raise FlashError("flash-no-complete-answer")
    parts = message["content"]
    if not isinstance(parts, list) or any(
        not isinstance(p, dict) or p.get("type") != "output_text" or not isinstance(p.get("text"), str)
        for p in parts
    ):
        raise FlashError("flash-no-complete-answer")
    answer = " ".join(p["text"] for p in parts).strip()
    if not answer:
        raise FlashError("flash-no-complete-answer")
    return answer
