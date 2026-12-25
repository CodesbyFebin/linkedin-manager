"""Redaction and provider-id extraction for anything that gets logged.

Two jobs, both about not writing raw provider traffic into the ledger:

* `redact()` walks a response and masks anything that looks like a credential
  (keys named like tokens, secrets, cookies, auth headers) and truncates long
  strings, so a ledger line or a terminal print never leaks a key or dumps a
  whole provider payload.
* `extract_provider_id()` picks a delivery id out of a provider response by
  field name. It never falls back to serialising the response: a receipt whose
  "post id" is a JSON blob is not evidence of anything.
"""
from __future__ import annotations

import re
from typing import Any, Optional

# Key names that carry credentials rather than content.
_SECRET_KEY = re.compile(
    r"(?i)(?:^|_)(?:token|secret|api[_-]?key|apikey|password|passwd|authorization|"
    r"auth|cookie|set-cookie|credential|session|bearer)(?:$|_)"
)

# A string that looks like a credential, wherever it appears.
_SECRET_VALUE = re.compile(
    r"(?:\b(?:sk_live_|sk-|ghp_|ghu_|ghs_|xox[baprs]-)[A-Za-z0-9_-]{6,}"
    r"|\bAKIA[0-9A-Z]{16}\b|\bBearer\s+[A-Za-z0-9._-]{10,})"
)

MAX_STRING = 240
MAX_ITEMS = 50
MAX_DEPTH = 6

REDACTED = "[redacted]"


def redact(obj: Any, *, _depth: int = 0) -> Any:
    """Return a log-safe copy of `obj`.

    Dict keys that name a credential are masked outright, any string that
    matches a known token prefix is masked in place, long strings are cut, and
    the walk is depth- and breadth-limited so a hostile payload cannot turn
    logging into an outage.
    """
    if _depth > MAX_DEPTH:
        return "[truncated]"
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for index, (key, value) in enumerate(obj.items()):
            if index >= MAX_ITEMS:
                out["..."] = f"[{len(obj) - MAX_ITEMS} more keys]"
                break
            name = str(key)
            out[name] = REDACTED if _SECRET_KEY.search(name) else redact(value, _depth=_depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        items = [redact(item, _depth=_depth + 1) for item in obj[:MAX_ITEMS]]
        if len(obj) > MAX_ITEMS:
            items.append(f"[{len(obj) - MAX_ITEMS} more items]")
        return items
    if isinstance(obj, str):
        if _SECRET_VALUE.search(obj):
            return _SECRET_VALUE.sub(REDACTED, obj)[:MAX_STRING]
        return obj if len(obj) <= MAX_STRING else obj[:MAX_STRING] + "...[truncated]"
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    return redact(str(obj), _depth=_depth + 1)


#: Field names that carry a delivery id, most specific first, per publish kind.
_ID_FIELDS: dict[str, tuple[tuple[str, ...], ...]] = {
    "post": (("postGroupId",), ("postId",), ("id",), ("postGroup", "id")),
    "comment": (("comment", "id"), ("commentId",), ("comment", "commentUrn"), ("id",)),
    "reply": (("comment", "id"), ("commentId",), ("comment", "commentUrn"), ("id",)),
    "reshare": (("result", "reshare", "id"), ("reshare", "id"), ("id",), ("urn",)),
    "reaction": (("id",), ("reactionId",)),
    "unpublish": (("id",), ("postGroupId",)),
}

#: What a delivery id may look like: ids, URNs and uuids. Anything else
#: (dicts, lists, prose, empty strings) is not an id.
_ID_VALUE = re.compile(r"^[A-Za-z0-9_.:\-()]{1,200}$")


def _dig(response: Any, path: tuple[str, ...]) -> Any:
    node = response
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def extract_provider_id(kind: str, response: Any) -> Optional[str]:
    """Return the provider's own id for a delivery, or None.

    None means "the provider accepted the call but did not name the result".
    Callers must treat that as an accepted-but-unidentified delivery: record
    it, do not invent an id, and do not retry.
    """
    if not isinstance(response, dict):
        return None
    for path in _ID_FIELDS.get(kind, (("id",),)):
        value = _dig(response, path)
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            value = str(value)
        if isinstance(value, str) and _ID_VALUE.match(value):
            return value
    return None
