"""Encryption at rest for small secrets in the database (today: each user's TOTP seed).

AES-256-GCM (the `cryptography` package). Stored form: ``v1:<key id>:<base64(nonce || ciphertext+tag)>``.
The record's purpose and owner (e.g. ``totp:42``) are bound as associated data, so a ciphertext copied to another
user's row does not decrypt.

Keys live in a JSON file outside the database and outside Git (``secrets/totp-keys.json``, mode 600)::

    {"active": "k2", "keys": {"k1": "<base64 32 bytes>", "k2": "<base64 32 bytes>"}}

A database dump alone therefore does not reveal any 2FA seed. Rotation adds a key, makes it active and re-encrypts
every row (``python -m app.cli rotate-totp-key``); the old key stays readable until ``retire-totp-key`` confirms
nothing uses it. Losing the key file means every user re-enrols 2FA (``reset-2fa``); passwords are unaffected.
"""
import base64
import json
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

PREFIX = "v1"


class SecretBoxError(Exception):
    pass


def _path() -> Path:
    return Path(get_settings().totp_key_file)


def load_keys(path: Path | None = None) -> dict:
    p = path or _path()
    try:
        data = json.loads(p.read_text())
    except FileNotFoundError:
        raise SecretBoxError(f"Encryption key file {p} is missing. Create it with "
                             f"`python -m app.cli init-totp-key` (once, on the host).") from None
    keys = {k: base64.b64decode(v) for k, v in data.get("keys", {}).items()}
    if data.get("active") not in keys or any(len(v) != 32 for v in keys.values()):
        raise SecretBoxError(f"Encryption key file {p} is malformed")
    return {"active": data["active"], "keys": keys}


def _write(path: Path, active: str, keys: dict[str, bytes]) -> None:
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"active": active, "keys": {k: base64.b64encode(v).decode() for k, v in keys.items()}}, f)
    os.replace(tmp, path)


def init_keys(path: Path | None = None) -> bool:
    """Create the key file with one fresh key. Returns False (and changes nothing) if it already exists."""
    p = path or _path()
    if p.exists():
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    _write(p, "k1", {"k1": AESGCM.generate_key(bit_length=256)})
    return True


def add_key(path: Path | None = None) -> str:
    """Add a new key and make it active. Existing ciphertexts stay readable with their own key."""
    p = path or _path()
    k = load_keys(p)
    n = max(int(kid[1:]) for kid in k["keys"] if kid[1:].isdigit()) + 1
    kid = f"k{n}"
    k["keys"][kid] = AESGCM.generate_key(bit_length=256)
    _write(p, kid, k["keys"])
    return kid


def remove_key(kid: str, path: Path | None = None) -> None:
    p = path or _path()
    k = load_keys(p)
    if kid == k["active"]:
        raise SecretBoxError("The active key cannot be removed")
    k["keys"].pop(kid, None)
    _write(p, k["active"], k["keys"])


def is_encrypted(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(PREFIX + ":")


def key_id(stored: str) -> str | None:
    return stored.split(":", 2)[1] if is_encrypted(stored) else None


def encrypt(plaintext: str, context: str) -> str:
    k = load_keys()
    nonce = secrets.token_bytes(12)
    ct = AESGCM(k["keys"][k["active"]]).encrypt(nonce, plaintext.encode(), context.encode())
    return f"{PREFIX}:{k['active']}:{base64.b64encode(nonce + ct).decode()}"


def decrypt(stored: str, context: str) -> str:
    if not is_encrypted(stored):
        raise SecretBoxError("Value is not encrypted")
    _, kid, blob = stored.split(":", 2)
    k = load_keys()
    if kid not in k["keys"]:
        raise SecretBoxError(f"Key {kid} is no longer available; the value cannot be read")
    raw = base64.b64decode(blob)
    try:
        return AESGCM(k["keys"][kid]).decrypt(raw[:12], raw[12:], context.encode()).decode()
    except InvalidTag:
        raise SecretBoxError("Value does not decrypt (wrong key, tampered, or copied from another record)") from None
