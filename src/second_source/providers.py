"""Bring-your-own-key model providers for optional spec improvement.

Second Source works fully without any key (NON_AI compiler). When the
operator supplies a key, a model may *propose* allowlisted spec edits
from public probe evidence only; an edit is kept solely when held-out
verification measurably improves. Keys are read from the environment,
sent only to the chosen provider endpoint, and never logged or stored.
"""
from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
from typing import Any

PROVIDERS: dict[str, dict[str, Any]] = {
    "muse": {"kind": "openai", "base_url": "https://api.meta.ai/v1",
             "model": "muse-spark-1.3", "key_env": "MODEL_API_KEY"},
    "openai": {"kind": "openai", "base_url": "https://api.openai.com/v1",
               "model": "gpt-4o-mini", "key_env": "OPENAI_API_KEY"},
    "gemini": {"kind": "openai",
               "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "model": "gemini-2.0-flash", "key_env": "GEMINI_API_KEY"},
    "ollama": {"kind": "openai", "base_url": "http://127.0.0.1:11434/v1",
               "model": "llama3.1", "key_env": None},
    "anthropic": {"kind": "anthropic",
                  "base_url": "https://api.anthropic.com/v1",
                  "model": "claude-sonnet-4-5", "key_env": "ANTHROPIC_API_KEY"},
}


class ProviderError(RuntimeError):
    pass


def available_providers() -> list[dict[str, Any]]:
    rows = []
    for name, cfg in PROVIDERS.items():
        key_env = cfg["key_env"]
        rows.append({
            "name": name, "model": _model_for(name), "key_env": key_env,
            "has_key": bool(os.environ.get(key_env)) if key_env else True,
            "requires_key": bool(key_env),
        })
    return rows


def _model_for(name: str) -> str:
    return os.environ.get("SECOND_SOURCE_MODEL") or PROVIDERS[name]["model"]


def _base_for(name: str) -> str:
    if name == "ollama" and os.environ.get("OLLAMA_HOST"):
        return os.environ["OLLAMA_HOST"].rstrip("/") + "/v1"
    override = os.environ.get("SECOND_SOURCE_BASE_URL")
    return override.rstrip("/") if override else PROVIDERS[name]["base_url"]


def resolve_provider(name: str | None = None) -> str:
    chosen = (name or os.environ.get("SECOND_SOURCE_PROVIDER") or "").lower()
    if chosen:
        if chosen not in PROVIDERS:
            raise ProviderError(f"unknown provider {chosen!r}; "
                                f"choose from {sorted(PROVIDERS)}")
        return chosen
    for candidate in ("muse", "openai", "anthropic", "gemini"):
        if os.environ.get(PROVIDERS[candidate]["key_env"] or ""):
            return candidate
    return "ollama"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward provider credentials across a redirect."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


_MAX_RESPONSE_BYTES = 1048576


def _post_json(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    opener = urllib.request.build_opener(
        _NoRedirect(), urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(_MAX_RESPONSE_BYTES + 1)
            if len(raw) > _MAX_RESPONSE_BYTES:
                raise ProviderError("provider response exceeds size cap")
            try:
                return json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as err:
                raise ProviderError(
                    "provider returned malformed JSON") from err
    except urllib.error.HTTPError as err:
        raise ProviderError(f"provider HTTP {err.code}") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise ProviderError(f"provider unreachable: {type(err).__name__}") from err


def chat(provider: str, *, system: str, user: str,
         max_tokens: int = 1200, timeout: float = 60.0) -> dict[str, Any]:
    cfg = PROVIDERS[provider]
    key_env = cfg["key_env"]
    key = os.environ.get(key_env, "") if key_env else ""
    if key_env and not key:
        raise ProviderError(f"{key_env} is not set for provider {provider}")
    model = _model_for(provider)
    if cfg["kind"] == "anthropic":
        data = _post_json(
            f"{_base_for(provider)}/messages",
            {"model": model, "max_tokens": max_tokens, "system": system,
             "messages": [{"role": "user", "content": user}]},
            {"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout)
        text = "".join(block.get("text", "") for block in data.get("content", []))
        usage = data.get("usage", {})
        return {"provider": provider, "model": model, "text": text,
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
                "response_id": data.get("id", "")}
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    data = _post_json(
        f"{_base_for(provider)}/chat/completions",
        {"model": model, "max_tokens": max_tokens,
         "messages": [{"role": "system", "content": system},
                      {"role": "user", "content": user}]},
        headers, timeout)
    choices = data.get("choices") or [{}]
    text = (choices[0].get("message") or {}).get("content", "")
    usage = data.get("usage", {})
    return {"provider": provider, "model": data.get("model", model),
            "text": text or "",
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
            "response_id": data.get("id", "")}


FIELD_RULE_KEYS = {"unique", "unique_case_insensitive", "trim", "nonempty",
                   "required", "minimum", "maximum", "default", "type"}
STATUS_KEYS = {"list", "get", "create", "update", "delete", "not_found",
               "delete_missing", "validation", "conflict"}


def apply_patch(spec: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply allowlisted model-proposed edits to a deep copy of the spec."""
    if len(ops) > 20:
        raise ProviderError("patch exceeds 20 operations")
    patched = copy.deepcopy(spec)
    collections = patched.get("collections", {})
    for op in ops:
        if not isinstance(op, dict):
            raise ProviderError("patch op is not an object")
        coll = collections.get(op.get("collection", ""))
        if coll is None:
            raise ProviderError(f"patch targets unknown collection: {op!r}")
        kind = op.get("op")
        if kind == "set_field_rule":
            field = coll.get("fields", {}).get(op.get("field", ""))
            if field is None or op.get("key") not in FIELD_RULE_KEYS:
                raise ProviderError(f"invalid field rule op: {op!r}")
            field[op["key"]] = op.get("value")
        elif kind == "set_status":
            value = op.get("value")
            if op.get("key") not in STATUS_KEYS or not isinstance(value, int) \
                    or not 100 <= value <= 599:
                raise ProviderError(f"invalid status op: {op!r}")
            coll.setdefault("statuses", {})[op["key"]] = value
        elif kind == "set_allow_unknown_fields":
            coll["allow_unknown_fields"] = bool(op.get("value"))
        elif kind == "set_list_wrapper":
            value = op.get("value")
            if value is not None and not isinstance(value, str):
                raise ProviderError(f"invalid list wrapper op: {op!r}")
            coll["list_wrapper"] = value
        else:
            raise ProviderError(f"patch op not allowlisted: {kind!r}")
    return patched


PATCH_SYSTEM = (
    "You improve a behavioral specification inferred from black-box API "
    "probes. Reply with ONLY a JSON object {\"ops\": [...]}. Allowed ops: "
    "set_field_rule {collection, field, key, value} with key in "
    "unique|unique_case_insensitive|trim|nonempty|required|minimum|maximum|"
    "default|type; set_status {collection, key, value}; "
    "set_allow_unknown_fields {collection, value}; set_list_wrapper "
    "{collection, value}. Propose at most 8 ops, only where the public "
    "evidence supports a change. If nothing should change, return {\"ops\": []}."
)


def propose_patch(*, spec: dict[str, Any], public_summary: str,
                  provider: str | None = None) -> dict[str, Any]:
    """One bounded model call. Receives public evidence only."""
    chosen = resolve_provider(provider)
    user = (
        "Current spec (JSON):\n" + json.dumps(spec)[:12000] +
        "\n\nPublic probe evidence and aggregate mismatch categories:\n" +
        public_summary[:8000]
    )
    result = chat(chosen, system=PATCH_SYSTEM, user=user)
    text = result["text"]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ProviderError("model did not return a JSON object")
    try:
        payload = json.loads(text[start:end + 1])
    except json.JSONDecodeError as err:
        raise ProviderError("model returned malformed JSON") from err
    ops = payload.get("ops")
    if not isinstance(ops, list):
        raise ProviderError("model JSON has no ops list")
    return {"provider": chosen, "model": result["model"],
            "response_id": result["response_id"],
            "input_tokens": result["input_tokens"],
            "output_tokens": result["output_tokens"], "ops": ops}

