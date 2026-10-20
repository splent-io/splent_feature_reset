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

OLD_PASSWORD = "analytical"
NEW_PASSWORD = "difference-engine"


class _Mail:
    """Stands in for mail's MailService and keeps what it is asked to send."""

    sent = []

    def send(self, to, subject, body, reply_to=None):
        _Mail.sent.append((to, subject, body))
        return True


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
