"""A password reset reaches only the account's own address, and works once.

reset looked the account up with the database collation, which matches other
spellings of an address, then signed the typed text and mailed the link to
it: a look-alike address could take over the account. It also called a mail
API that mail no longer offers, so no link was ever sent. The link was a
signed address that worked until it expired however often it was followed,
and a malformed one answered 500.

A link now carries one of auth's one-time tokens: the account is found by
its canonical address, the link goes to the address it has, and following
it spends it in the same transaction that sets the password.
"""

import re
from datetime import timedelta

import pytest
from werkzeug.security import check_password_hash

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.models import AuthToken, utcnow
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_auth.tokens import PASSWORD_RESET, OneTimeTokenService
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
    """A reset link for the account with ``address``, as forgot mails it."""
    with test_client.application.test_request_context():
        user = UserRepository().find_by_email(address)
        return OneTimeTokenService().issue(
            user, PASSWORD_RESET, 3600, target=user.email
        )


def _link_in(body):
    return re.search(r"/reset/password/(\S+)", body).group(1)


@pytest.fixture
def auth_1_23():
    """What auth 1.23 brings (a page that runs no other site's script, the
    breach check, accounts carried over and accounts without a password of
    their own). A product that still pins an older auth skips it."""
    from splent_io.splent_feature_auth import tokens

    if not hasattr(tokens, "keep_token_private"):
        pytest.skip("this auth is older than 1.23")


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


def test_the_link_is_on_the_sites_address_whatever_the_host_header(
    test_client, mail, account, monkeypatch
):
    """The link was built from the request's Host, which the client writes:
    a request for someone else's address with a forged Host mailed them a
    link to the forger's site, token included."""
    monkeypatch.setenv("SERVER_NAME", "hub.example.org")
    monkeypatch.delenv("PREFERRED_URL_SCHEME", raising=False)

    test_client.post(
        "/reset/forgot",
        data={"email": "ada@example.com"},
        headers={"Host": "evil.example"},
    )

    [(_, _, body)] = mail
    assert "https://hub.example.org/reset/password/" in body
    assert "evil.example" not in body


def test_an_account_gets_a_few_links_an_hour_not_a_mailbox_full(
    test_client, mail, account
):
    """The form mails whatever address is typed. Past the account's budget
    the answer is the same and nothing goes out."""
    from splent_io.splent_feature_reset.routes import FORGOT_PER_ACCOUNT

    for _ in range(FORGOT_PER_ACCOUNT + 2):
        response = test_client.post("/reset/forgot", data={"email": "ada@example.com"})
        assert response.status_code == 302

    assert len(mail) == FORGOT_PER_ACCOUNT


def test_an_accented_look_alike_gets_no_link(test_client, mail, account):
    """The collation took "ädä@example.com" for ada@example.com."""
    test_client.post("/reset/forgot", data={"email": "\u00e4d\u00e4@example.com"})

    assert mail == []


def test_a_link_of_the_old_kind_lands_on_a_page_not_an_error(
    test_client, mail, account
):
    """The links mailed before reset used auth's tokens were signed
    addresses. They, and anything else that is not a token, get the page
    that offers a new link."""
    from itsdangerous import URLSafeTimedSerializer

    old = URLSafeTimedSerializer(test_client.application.config["SECRET_KEY"]).dumps(
        "ada@example.com", salt="email-confirm"
    )
    for token in (old, "not-a-token", "a" * 300):
        page = test_client.get(f"/reset/password/{token}")
        assert page.status_code == 410
        assert b'action="/reset/forgot"' in page.data
        posted = test_client.post(
            f"/reset/password/{token}",
            data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
        )
        assert posted.status_code == 410
    assert _password_is(test_client, account, OLD_PASSWORD)


def test_the_mailed_link_works_once(test_client, mail, account):
    test_client.post("/reset/forgot", data={"email": "ada@example.com"})
    token = _link_in(mail[0][2])

    first = test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )
    again = test_client.post(
        f"/reset/password/{token}",
        data={"password": "yet-another-one", "confirm_password": "yet-another-one"},
    )

    assert first.status_code == 302
    assert again.status_code == 410
    assert b'data-link-state="used"' in again.data
    assert _password_is(test_client, account, NEW_PASSWORD)


def test_an_expired_link_says_so_and_offers_a_new_one(test_client, mail, account):
    token = _token_for(test_client, "ada@example.com")
    with test_client.application.app_context():
        db.session.query(AuthToken).update(
            {"expires_at": utcnow() - timedelta(minutes=1)}
        )
        db.session.commit()

    page = test_client.get(f"/reset/password/{token}")

    assert page.status_code == 410
    assert b'data-link-state="expired"' in page.data
    assert b'action="/reset/forgot"' in page.data


def test_a_newer_link_kills_the_older_one_once_followed(test_client, mail, account):
    older = _token_for(test_client, "ada@example.com")
    newer = _token_for(test_client, "ada@example.com")

    test_client.post(
        f"/reset/password/{newer}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    assert test_client.get(f"/reset/password/{older}").status_code == 410


def test_the_reset_ends_the_other_sessions(test_client, mail, account):
    with test_client.application.app_context():
        before = db.session.get(User, account).session_version
    token = _token_for(test_client, "ada@example.com")

    test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    with test_client.application.app_context():
        assert db.session.get(User, account).session_version == before + 1


def test_a_switched_off_account_gets_no_link(test_client, mail, account):
    with test_client.application.app_context():
        db.session.get(User, account).disable()
        db.session.commit()

    test_client.post("/reset/forgot", data={"email": "ada@example.com"})

    assert mail == []


def test_the_page_with_the_token_sends_it_nowhere(test_client, mail, account):
    token = _token_for(test_client, "ada@example.com")

    page = test_client.get(f"/reset/password/{token}")

    assert page.status_code == 200
    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert "no-store" in page.headers["Cache-Control"]


def test_the_page_with_the_token_runs_no_other_sites_script(
    test_client, mail, account, auth_1_23
):
    token = _token_for(test_client, "ada@example.com")

    page = test_client.get(f"/reset/password/{token}")

    assert "script-src 'self'" in page.headers.getlist("Content-Security-Policy")[-1]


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


def test_a_password_the_database_refuses_asks_to_try_again(
    test_client, mail, account, monkeypatch
):
    """The driver's message goes to the log; the reader is told the link
    still works, on the same page (ID-15)."""
    from sqlalchemy.exc import OperationalError

    from splent_io.splent_feature_auth.services import AuthenticationService

    token = _token_for(test_client, "ada@example.com")

    def refuse(self, raw, password):
        raise OperationalError("UPDATE user", {}, Exception("server has gone away"))

    monkeypatch.setattr(AuthenticationService, "reset_password_with_token", refuse)
    with test_client.session_transaction() as session:
        session["locale"] = "en"

    response = test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    assert response.status_code == 503
    assert b"could not be changed right now" in response.data
    assert b"gone away" not in response.data
    assert _password_is(test_client, account, OLD_PASSWORD)
    assert mail == []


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


def test_a_password_found_in_a_breach_is_refused(
    test_client, test_app, monkeypatch, mail, account, in_english, auth_1_23
):
    """auth's breach check, when the product turns it on, applies here as on
    every form that sets a password. The range API is replaced."""
    from splent_io.splent_feature_auth import passwords

    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_BREACH_CHECK", True)
    monkeypatch.setattr(passwords, "is_breached", lambda p: p == "password1234")

    refused = _reset_with(test_client, "password1234")

    assert refused.status_code == 400
    assert "data breach" in refused.get_data(as_text=True)
    assert _password_is(test_client, account, OLD_PASSWORD)
    assert _reset_with(test_client, NEW_PASSWORD).status_code == 302


# ── Accounts auth 1.23 tells apart ───────────────────────────────────────────


def _account_with(test_client, email, **state):
    with test_client.application.app_context():
        user = User(email=email, password=OLD_PASSWORD, **state)
        db.session.add(user)
        db.session.commit()
        return user.id


def test_a_reset_link_confirms_the_address_of_an_account_carried_over(
    test_client, mail, auth_1_23
):
    """The link reached the address, which is the proof a carried-over
    account was missing."""
    user_id = _account_with(
        test_client,
        "old@example.com",
        account_origin="legacy_v2",
        email_verified_at=None,
    )
    token = _token_for(test_client, "old@example.com")

    test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    with test_client.application.app_context():
        user = db.session.get(User, user_id)
        assert user.email_verified_via == "reset"
        assert user.may_act_sensitively() is True


def test_an_account_a_provider_opened_gets_a_password_of_its_own(
    test_client, mail, auth_1_23
):
    """Nobody knew its password; the one set through the link is usable, so
    the provider can be disconnected afterwards."""
    with test_client.application.app_context():
        user = User(email="orcid@example.com", has_usable_password=False)
        db.session.add(user)
        db.session.commit()
        user_id = user.id
    token = _token_for(test_client, "orcid@example.com")

    test_client.post(
        f"/reset/password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    with test_client.application.app_context():
        assert db.session.get(User, user_id).has_usable_password is True
    assert _password_is(test_client, user_id, NEW_PASSWORD)


@pytest.fixture
def csrf_as_in_production(test_client, monkeypatch):
    """The product's CSRF check as it runs in production, strict over HTTPS
    (the tests' configuration turns it off): bound to the test app for one
    test, and taken away after it."""
    import copy

    from flask_wtf.csrf import CSRFProtect
    from splent_framework.managers import csrf_manager

    app = test_client.application
    for attr in ("before_request_funcs", "template_context_processors"):
        monkeypatch.setattr(app, attr, copy.copy(getattr(app, attr)))
        for key, funcs in getattr(app, attr).items():
            getattr(app, attr)[key] = list(funcs)
    monkeypatch.setattr(app, "_got_first_request", False)
    monkeypatch.setitem(app.jinja_env.globals, "csrf_token", None)
    monkeypatch.setitem(app.extensions, "csrf", None)
    for key, value in {
        "WTF_CSRF_ENABLED": True,
        "WTF_CSRF_SSL_STRICT": True,
        "WTF_CSRF_CHECK_DEFAULT": True,
        "WTF_CSRF_METHODS": {"POST"},
        "WTF_CSRF_FIELD_NAME": "csrf_token",
        "WTF_CSRF_TIME_LIMIT": 3600,
    }.items():
        monkeypatch.setitem(app.config, key, value)
    csrf = CSRFProtect()
    for view in csrf_manager._pending_exemptions:
        csrf.exempt(view)
    csrf.init_app(app)
    monkeypatch.setattr(app, "_got_first_request", True)
    return csrf


def _form_token(page):
    return re.search(
        r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)
    ).group(1)


def test_a_new_password_is_set_over_https_without_a_referer(
    test_client, mail, account, csrf_as_in_production
):
    # The page sends no Referer (it holds the token), so the browser sends
    # none with the form: the strict check refused every new password.
    token = _token_for(test_client, "ada@example.com")
    https = {"base_url": "https://localhost"}
    page = test_client.get(f"/reset/password/{token}", **https)
    assert page.headers["Referrer-Policy"] == "no-referrer"

    response = test_client.post(
        f"/reset/password/{token}",
        data={
            "password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
            "csrf_token": _form_token(page),
        },
        **https,
    )

    assert response.status_code == 302
    assert _password_is(test_client, account, NEW_PASSWORD)


def test_the_new_password_form_still_needs_its_csrf_token(
    test_client, mail, account, csrf_as_in_production
):
    token = _token_for(test_client, "ada@example.com")
    https = {"base_url": "https://localhost"}
    test_client.get(f"/reset/password/{token}", **https)

    for sent in ({}, {"csrf_token": "forged"}):
        response = test_client.post(
            f"/reset/password/{token}",
            data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD, **sent},
            **https,
        )
        assert response.status_code == 400
    assert _password_is(test_client, account, OLD_PASSWORD)


def test_the_other_forms_keep_the_strict_check(
    test_client, mail, csrf_as_in_production
):
    page = test_client.get("/reset/forgot", base_url="https://localhost")
    response = test_client.post(
        "/reset/forgot",
        data={"email": "ada@example.com", "csrf_token": _form_token(page)},
        base_url="https://localhost",
    )
    assert response.status_code == 400
    assert mail == []


def test_the_page_of_a_link_that_no_longer_works_keeps_it_too(test_client):
    page = test_client.get("/reset/password/not-a-token")

    assert page.status_code == 410
    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert "no-store" in page.headers["Cache-Control"]


def test_links_asked_for_at_once_do_not_pass_the_budget(
    test_client, mail, account, monkeypatch
):
    """Every request saw room before any of them counted."""
    from splent_framework.ratelimit import SharedThrottle

    from splent_io.splent_feature_reset.routes import FORGOT_PER_ACCOUNT

    monkeypatch.setattr(SharedThrottle, "retry_after", lambda *a, **kw: 0)

    for _ in range(FORGOT_PER_ACCOUNT + 3):
        test_client.post("/reset/forgot", data={"email": "ada@example.com"})

    assert len(mail) == FORGOT_PER_ACCOUNT
