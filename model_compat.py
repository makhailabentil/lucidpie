"""Call any OpenAI chat model with the same code.

Newer models (GPT-5 / GPT-6 families, reasoning models) reject `max_tokens` (they take `max_completion_tokens`)
and often reject a custom `temperature`. Rather than hard-coding which model takes what, a call that is rejected
for one of those parameters is retried once with the newer form, and the model is remembered so later calls go
straight to the form it accepts. Needed for moving off gpt-4o-mini before it retires.
"""
from __future__ import annotations

import threading
from typing import Any, Dict

_NEW_STYLE: Dict[str, bool] = {}
_lock = threading.Lock()


def _newer_form(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    k = dict(kwargs)
    if "max_tokens" in k:
        k["max_completion_tokens"] = k.pop("max_tokens")
    k.pop("temperature", None)
    return k


def _is_param_rejection(exc: Exception) -> bool:
    msg = str(exc).lower()
    return ("max_tokens" in msg or "temperature" in msg or "max_completion_tokens" in msg
            or "unsupported_parameter" in msg or "unsupported value" in msg)


def create_chat(client: Any, **kwargs: Any) -> Any:
    """client.chat.completions.create(**kwargs), adapting parameters for models that need the newer form."""
    if "reasoning_effort" in kwargs:
        # Only thinking models take a reasoning effort: anything else gets the call without it.
        try:
            return _create(client, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if "reasoning" not in str(exc).lower():
                raise
            kwargs = {k: v for k, v in kwargs.items() if k != "reasoning_effort"}
    return _create(client, **kwargs)


def _create(client: Any, **kwargs: Any) -> Any:
    model = str(kwargs.get("model") or "")
    with _lock:
        newer = _NEW_STYLE.get(model)
    if newer:
        return client.chat.completions.create(**_newer_form(kwargs))
    try:
        return client.chat.completions.create(**kwargs)
    except Exception as exc:  # noqa: BLE001
        if not _is_param_rejection(exc):
            raise
        out = client.chat.completions.create(**_newer_form(kwargs))
        with _lock:
            _NEW_STYLE[model] = True
        return out
