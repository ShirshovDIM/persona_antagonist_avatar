"""JSON decision transport for a locally loaded llama.cpp model. No cloud fallback."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import http.client
import json


REPLY_LIMIT = 128 * 1024


class LocalDecisionError(RuntimeError):
    """No usable model reply. The caller must not substitute a different plan."""


@dataclass(frozen=True)
class LocalDecision:
    port: int = 18087
    model: str = "false-bottom"
    io_timeout: float = 3.0
    max_tokens: int = 256

    def request(self, *, instructions: str, snapshot: dict, schema: dict) -> dict:
        """Blocking I/O for a worker or benchmark, never the physics thread."""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(snapshot, ensure_ascii=False, allow_nan=False)},
            ],
            "response_format": {"type": "json_schema", "schema": schema},
            "stream": False,
            "max_tokens": self.max_tokens,
            "temperature": 0,
            "reasoning_effort": "none",
            "chat_template_kwargs": {"enable_thinking": False},
        }
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        # No configurable host, environment proxy, redirects, or other provider.
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.io_timeout)) as connection:
                connection.request("POST", "/v1/chat/completions", data, {"Content-Type": "application/json"})
                with connection.getresponse() as response:
                    if response.status != 200:
                        raise LocalDecisionError(f"local HTTP {response.status}")
                    raw = response.read(REPLY_LIMIT + 1)
        except (OSError, http.client.HTTPException) as exc:
            raise LocalDecisionError("local model not reachable or I/O timeout") from exc
        if len(raw) > REPLY_LIMIT:
            raise LocalDecisionError("local reply exceeds size limit")
        return _decode_plan(raw)


def _decode_plan(raw: bytes) -> dict:
    try:
        choices = json.loads(raw)["choices"]
        if len(choices) != 1 or choices[0]["finish_reason"] != "stop":
            raise LocalDecisionError("local generation incomplete")
        content = json.loads(choices[0]["message"]["content"])
        if not isinstance(content, dict):
            raise LocalDecisionError("local plan is not a JSON object")
        return content
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LocalDecisionError("invalid local model response") from exc
