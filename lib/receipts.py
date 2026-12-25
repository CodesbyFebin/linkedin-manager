"""Optional Ed25519 signatures on approval receipts.

The ledger is already tamper-evident: each entry hashes the previous one, so
editing history means recomputing the chain from that point. A signature adds
something the chain alone cannot give: a receipt that can be handed to a third
party and checked against a public key, without trusting the database it came
from.

`cryptography` is optional. Without it, receipts are still issued and the
hash chain still verifies; the receipt simply carries `"signature": null`
with `"signature_alg": "none"` and says so, rather than pretending.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Optional

from . import approval_store

ALG = "ed25519"


def _available() -> bool:
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: F401
    except Exception:
        return False
    return True


def key_path() -> Path:
    return approval_store.db_path().parent / "receipt_ed25519.key"


def _load_or_create_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    path = key_path()
    if path.exists():
        return serialization.load_pem_private_key(path.read_bytes(), password=None)
    key = Ed25519PrivateKey.generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def public_key_b64() -> Optional[str]:
    """The public half of the receipt key, for a verifier that has no access
    to this machine's private key."""
    if not _available():
        return None
    from cryptography.hazmat.primitives import serialization

    key = _load_or_create_key()
    raw = key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(raw).decode("ascii")


def _signing_bytes(receipt: dict[str, Any]) -> bytes:
    body = {k: v for k, v in receipt.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    """Return the receipt with a `signature` and `signature_alg` added."""
    signed = dict(receipt)
    if not _available():
        signed["signature"] = None
        signed["signature_alg"] = "none"
        return signed
    from cryptography.hazmat.primitives import serialization

    key = _load_or_create_key()
    # The signature covers the receipt plus the metadata that says how to check
    # it; only the `signature` field itself is left out of its own input.
    signed["signature_alg"] = ALG
    signed["public_key"] = base64.b64encode(
        key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    ).decode("ascii")
    signed["signature"] = base64.b64encode(key.sign(_signing_bytes(signed))).decode("ascii")
    return signed


def verify_receipt(receipt: dict[str, Any], public_key: Optional[str] = None) -> bool:
    """Check a receipt's signature against the embedded or supplied public key."""
    if receipt.get("signature_alg") != ALG:
        return False
    if not _available():
        return False
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    encoded = public_key or receipt.get("public_key")
    if not encoded or not receipt.get("signature"):
        return False
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(encoded))
        key.verify(base64.b64decode(receipt["signature"]), _signing_bytes(receipt))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def receipt_for(dispatch_id: str) -> dict[str, Any]:
    """Build and sign the receipt for one dispatch."""
    return sign_receipt(approval_store.build_receipt(dispatch_id))
