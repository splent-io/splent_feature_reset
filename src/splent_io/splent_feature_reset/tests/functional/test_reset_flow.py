"""A password reset reaches only the account's own address.

reset looked the account up with the database collation, which matches other
spellings of an address, then signed the typed text and mailed the link to
it: a look-alike address could take over the account. It also called a mail
API that mail no longer offers, so no link was ever sent.
"""

import pytest
from werkzeug.security import check_password_hash

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_reset.services import ResetService
from splent_io.splent_feature_reset.signals import reset_submitting

OLD_PASSWORD = "analytical"
NEW_PASSWORD = "difference-engine"


class _Mail:
    """Stands in for mail's MailService and keeps what it is asked to send."""

    sent = []

    def send(self, to, subject, body, reply_to=None):
        _Mail.sent.append((to, subject, body))
        return True


@pytest.fixture(autouse=True)
def no_checks():
    """No listener of reset-submitting: a product may protect the form with
    a captcha, which these tests do not answer (test_reset_submitting.py
    covers the checks)."""
    others = list(reset_submitting.receivers_for(None))
    for receiver in others:
        reset_submitting.disconnect(receiver)
    yield
    for receiver in others:
        reset_submitting.connect(receiver)


@pytest.fixture
def mail(test_client, monkeypatch):
    _Mail.sent = []
    monkeypatch.setitem(test_client.application.splent_services, "MailService", _Mail)
    return _Mail.sent


@pytest.fixture
def account(test_client):
    with test_client.application.app_context():
        user = UserRepository().create(
            email="ada@example.com", password=OLD_PASSWORD, active=True
        )
        return user.id


def _token_for(test_client, address):
    with test_client.application.test_request_context():
        return ResetService().get_serializer().dumps(address, salt="email-confirm")


def _password_is(test_client, user_id, password):
    with test_client.application.app_context():
        return check_password_hash(db.session.get(User, user_id).password, password)


def test_the_answer_is_the_same_without_an_account(test_client, mail):
    response = test_client.post("/reset/forgot", data={"email": "nobody@example.com"})

    assert response.status_code == 302
    assert mail == []


def test_the_link_goes_to_the_stored_address(test_client, mail, account):
    test_client.post("/reset/forgot", data={"email": "ADA@example.com"})

    [(to, _, body)] = mail
    assert to == "ada@example.com"
    assert "/reset/password/" in body


def test_a_token_for_another_spelling_is_refused(test_client, mail, account):
    token = _token_for(test_client, "ADA@example.com")

    response = test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    assert response.status_code == 404
    assert _password_is(test_client, account, OLD_PASSWORD)


def test_a_short_password_is_refused(test_client, mail, account):
    token = _token_for(test_client, "ada@example.com")

    response = test_client.post(
        f"/reset/password/{token}",
        data={"password": "short", "confirm_password": "short"},
    )

    assert response.status_code == 400
    assert _password_is(test_client, account, OLD_PASSWORD)


def test_the_reset_changes_the_password_and_tells_the_owner(test_client, mail, account):
    token = _token_for(test_client, "ada@example.com")

    response = test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    assert response.status_code == 302
    assert _password_is(test_client, account, NEW_PASSWORD)
    assert [to for to, _, _ in mail] == ["ada@example.com"]


# ── auth's password policy ───────────────────────────────────────────────────
#
# The reset page carried its own 8, so a product that asked auth for longer
# passwords still took an 8-character one through a reset link. It now asks
# auth's passwords module, the one every other form that sets a password
# follows. The settings are changed on the product's config for one test.


@pytest.fixture
def in_english(test_app, test_client, monkeypatch):
    """auth's messages are translated, and these tests read English."""
    supported = list(test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "en" not in supported:
        monkeypatch.setitem(
            test_app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "en"]
        )
    with test_client.session_transaction() as session:
        session["locale"] = "en"


def _reset_with(test_client, password, confirmation=None):
    token = _token_for(test_client, "ada@example.com")
    return test_client.post(
        f"/reset/password/{token}",
        data={
            "password": password,
            "confirm_password": password if confirmation is None else confirmation,
        },
    )


def test_the_reset_follows_the_products_minimum(
    test_client, test_app, monkeypatch, mail, account, in_english
):
    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_MIN_LENGTH", 12)

    refused = _reset_with(test_client, "a" * 11)

    assert refused.status_code == 400
    assert "at least 12 characters" in refused.get_data(as_text=True)
    assert _password_is(test_client, account, OLD_PASSWORD)

    accepted = _reset_with(test_client, "a" * 12)

    assert accepted.status_code == 302
    assert _password_is(test_client, account, "a" * 12)


def test_the_reset_refuses_a_password_longer_than_the_maximum(
    test_client, mail, account, in_english
):
    response = _reset_with(test_client, "a" * 129)

    assert response.status_code == 400
    assert "at most 128 characters" in response.get_data(as_text=True)
    assert _password_is(test_client, account, OLD_PASSWORD)


def test_the_reset_asks_twice_even_when_the_product_asks_once(
    test_client, test_app, monkeypatch, mail, account
):
    """AUTH_PASSWORD_CONFIRM only ever adds a second box, and this page has
    always had one."""
    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_CONFIRM", False)

    mismatch = _reset_with(test_client, NEW_PASSWORD, "something-else")
    blank = _reset_with(test_client, NEW_PASSWORD, "")

    assert mismatch.status_code == 400
    assert blank.status_code == 400
    assert _password_is(test_client, account, OLD_PASSWORD)
