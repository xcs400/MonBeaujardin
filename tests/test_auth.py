import pytest

from monbeaujardin.core import auth
from monbeaujardin.core import config


@pytest.fixture(autouse=True)
def no_env_password(monkeypatch):
    monkeypatch.delenv("DBGARDEN_UI_PASSWORD", raising=False)


def test_without_any_password_nothing_is_required():
    assert auth.enabled() and not auth.has_password() and not auth.required()
    assert not auth.check("") and not auth.check("n'importe quoi")


def test_environment_password_is_the_initial_password(monkeypatch):
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "initial")
    assert auth.has_password() and auth.required()
    assert auth.check("initial") and not auth.check("autre") and not auth.check("")


def test_chosen_password_is_stored_hashed_and_replaces_the_environment_one(monkeypatch):
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "initial")
    auth.set_password("nouveau")
    stored = config.load()["password_hash"]
    assert stored.startswith("pbkdf2_sha256$") and "nouveau" not in stored
    assert auth.check("nouveau") and not auth.check("initial")


def test_hash_is_salted_and_verifiable():
    a, b = auth.hash_password("secret"), auth.hash_password("secret")
    assert a != b
    assert auth._verify("secret", a) and auth._verify("secret", b) and not auth._verify("Secret", a)
    assert not auth._verify("secret", "n'importe quoi") and not auth._verify("secret", "")


def test_password_too_short_is_refused():
    with pytest.raises(ValueError, match="au moins"):
        auth.set_password("abc")
    assert not auth.has_password()


def test_checkbox_disables_the_password(monkeypatch):
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "initial")
    auth.set_enabled(False)
    assert not auth.enabled() and not auth.required() and auth.has_password()
    auth.set_enabled(True)
    assert auth.required()


def test_cannot_enable_without_a_password():
    auth.set_enabled(False)
    with pytest.raises(ValueError, match="Choisis"):
        auth.set_enabled(True)
    assert not auth.enabled()


def test_changing_the_password_invalidates_other_sessions():
    auth.set_password("premier")
    before = auth.fingerprint()
    auth.set_password("deuxieme")
    assert auth.fingerprint() != before
