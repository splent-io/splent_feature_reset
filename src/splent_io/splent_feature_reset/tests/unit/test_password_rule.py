"""The rule a new password set through a reset link follows.

auth owns the password policy, and the reset page asks it. A product may
still pin an auth from before that policy existed, and then the page keeps
the fixed rule it always had instead of breaking.
"""

import sys
import types

import pytest
from flask import Flask
from flask_babel import Babel

from splent_io.splent_feature_reset.services import (
    FALLBACK_MIN_PASSWORD_LENGTH,
    ResetService,
)

AUTH_PASSWORDS = "splent_io.splent_feature_auth.passwords"

check = ResetService.password_problem


def _app(**config):
    app = Flask(__name__)
    app.config.update(config)
    Babel(app)
    return app


@pytest.fixture(params=["no module", "no function"])
def older_auth(request, monkeypatch):
    """An auth without passwords.py, or one whose module lacks the function."""
    if request.param == "no module":
        monkeypatch.setitem(sys.modules, AUTH_PASSWORDS, None)
    else:
        monkeypatch.setitem(sys.modules, AUTH_PASSWORDS, types.ModuleType("passwords"))


# ── With auth's policy ───────────────────────────────────────────────────────


def test_the_products_minimum_applies():
    with _app(AUTH_PASSWORD_MIN_LENGTH=12).app_context():
        assert "12" in check("a" * 11, "a" * 11)
        assert check("a" * 12, "a" * 12) is None


def test_a_password_longer_than_auths_maximum_is_refused():
    assert check("a" * 128, "a" * 128) is None
    assert "128" in check("a" * 129, "a" * 129)


def test_the_second_copy_is_always_compared():
    with _app(AUTH_PASSWORD_CONFIRM=False).app_context():
        assert check("long-enough-1", "long-enough-2") is not None
        assert check("long-enough-1", "") is not None
        assert check("long-enough-1", None) is not None
        assert check("long-enough-1", "long-enough-1") is None


# ── With an older auth ───────────────────────────────────────────────────────


def test_an_older_auth_keeps_the_fixed_rule(older_auth):
    assert FALLBACK_MIN_PASSWORD_LENGTH == 8
    assert check("1234567", "1234567") == "The password needs at least 8 characters."
    assert check("12345678", "12345678") is None
    assert check("12345678", "87654321") == "The passwords do not match."


def test_an_older_auth_ignores_settings_it_does_not_know(older_auth):
    """Those settings belong to the newer auth, which is not installed."""
    with _app(AUTH_PASSWORD_MIN_LENGTH=12).app_context():
        assert check("a" * 10, "a" * 10) is None
