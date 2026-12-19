"""Mot de passe de l'application.

L'application est mono-utilisateur : il n'y a pas de nom d'utilisateur, seulement un mot de passe.

* Le mot de passe choisi dans Paramètres → User est enregistré **haché** (PBKDF2 + sel) dans
  `config.json` (clés `password_hash` et `password_enabled`).
* Tant qu'aucun mot de passe n'a été choisi, la variable d'environnement `DBGARDEN_UI_PASSWORD`
  (Docker : `1234` par défaut) sert de mot de passe initial.
* La case « Protéger par un mot de passe » (`password_enabled`) permet de le désactiver :
  l'application démarre alors directement, sans page de connexion.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from monbeaujardin.core import config

ITERATIONS = 200_000
MIN_LENGTH = 4


def env_password() -> str:
    return os.environ.get("DBGARDEN_UI_PASSWORD", "")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _stored_hash() -> str:
    return str(config.load().get("password_hash") or "")


def has_password() -> bool:
    """Un mot de passe existe-t-il (choisi dans l'application, ou initial via l'environnement) ?"""
    return bool(_stored_hash() or env_password())


def enabled() -> bool:
    """La case « Protéger par un mot de passe » est-elle cochée ? (oui par défaut)"""
    return bool(config.load().get("password_enabled", True))


def required() -> bool:
    """La page de connexion est-elle exigée ? Oui si la protection est activée et qu'un mot de passe existe."""
    return enabled() and has_password()


def check(password: str) -> bool:
    stored = _stored_hash()
    if stored:
        return _verify(password or "", stored)
    expected = env_password()
    return bool(expected) and hmac.compare_digest((password or "").encode("utf-8"),
                                                  expected.encode("utf-8"))


def fingerprint() -> str:
    """Empreinte du mot de passe courant : une session ouverte avant un changement n'est plus valable."""
    stored = _stored_hash() or ("env:" + env_password())
    return hashlib.sha256(stored.encode("utf-8")).hexdigest()[:20]


def set_password(new_password: str) -> None:
    if len(new_password or "") < MIN_LENGTH:
        raise ValueError(f"Le mot de passe doit comporter au moins {MIN_LENGTH} caractères.")
    config.update(password_hash=hash_password(new_password))


def set_enabled(flag: bool) -> None:
    if flag and not has_password():
        raise ValueError("Choisis d'abord un mot de passe.")
    config.update(password_enabled=bool(flag))
