"""Other features can turn a request for a reset link down.

The form that asks for a link needs no account and sends a mail to whatever
address is typed, so it is a form a bot fills in. reset sends
reset-submitting before it looks the address up, and a listener that
answers False (a captcha) refuses the request: no mail goes out, and the
form comes back with the address typed and a generic error.
"""

import pytest

from splent_framework.hooks.template_hooks import (
    register_template_hook,
    remove_template_hook,
)
from splent_io.splent_feature_reset import routes
from splent_io.splent_feature_reset.signals import reset_submitting

EMAIL = "ada@example.com"


@pytest.fixture(autouse=True)
def in_english(test_app, test_client, monkeypatch):
    """These tests read the refusal in English, whatever language the
    product under test serves by default."""
    supported = test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"]
    if isinstance(supported, str):
        supported = [code.strip() for code in supported.split(",") if code.strip()]
    if "en" not in supported:
        supported = [*supported, "en"]
    monkeypatch.setitem(test_app.config, "BABEL_SUPPORTED_LOCALES", list(supported))
    with test_client.session_transaction() as session:
        session["locale"] = "en"


@pytest.fixture
def asked(monkeypatch):
    """The addresses a link was asked for, in place of sending one."""
    addresses = []
    monkeypatch.setattr(
        routes.reset_service,
        "send_reset_password_mail",
        lambda email: addresses.append(email),
    )
    return addresses


@pytest.fixture
def only(test_client):
    """Leave ``check`` as the only listener of reset-submitting, and put
    the product's back afterwards (a captcha may protect the form)."""
    connected = []
    others = list(reset_submitting.receivers_for(None))
    for receiver in others:
        reset_submitting.disconnect(receiver)

    def listen(check):
        reset_submitting.connect(check)
        connected.append(check)

    yield listen
    for check in connected:
        reset_submitting.disconnect(check)
    for receiver in others:
        reset_submitting.connect(receiver)


def test_the_request_is_sent_with_the_form_and_the_address(test_client, asked, only):
    seen = []

    def check(sender, form=None, remoteip=None, **kwargs):
        seen.append((form.get("email"), remoteip))

    only(check)

    test_client.post("/reset/forgot", data={"email": EMAIL})

    assert seen == [(EMAIL, "127.0.0.1")]


def test_a_check_that_says_false_refuses_the_request(test_client, asked, only):
    only(lambda sender, **kwargs: False)

    response = test_client.post("/reset/forgot", data={"email": EMAIL})

    assert response.status_code == 200
    assert asked == []
    html = response.get_data(as_text=True)
    assert routes.NOT_VERIFIED in html
    assert f'value="{EMAIL}"' in html


@pytest.mark.parametrize("answer", [None, True])
def test_a_check_with_nothing_against_it_lets_it_through(
    test_client, asked, only, answer
):
    only(lambda sender, **kwargs: answer)

    response = test_client.post("/reset/forgot", data={"email": EMAIL})

    assert response.status_code == 302
    assert asked == [EMAIL]


def test_without_a_listener_the_request_goes_through(test_client, asked, only):
    response = test_client.post("/reset/forgot", data={"email": EMAIL})

    assert response.status_code == 302
    assert asked == [EMAIL]


def test_the_refusal_says_nothing_about_the_address(test_client, asked, only):
    """The same answer for an address with an account and one without."""
    only(lambda sender, **kwargs: False)

    known = test_client.post("/reset/forgot", data={"email": EMAIL})
    unknown = test_client.post("/reset/forgot", data={"email": "nobody@example.com"})

    assert known.status_code == unknown.status_code == 200
    assert routes.NOT_VERIFIED in unknown.get_data(as_text=True)


# ── The slot for the widget ─────────────────────────────────────────────────


def _widget():
    return '<input name="test-widget" data-test-widget>'


@pytest.fixture
def slot_filled():
    register_template_hook("reset.form_fields", _widget)
    yield
    remove_template_hook("reset.form_fields", _widget)


def test_the_slot_sits_inside_the_form_above_the_button(test_client, slot_filled):
    html = test_client.get("/reset/forgot").get_data(as_text=True)

    widget = html.index("data-test-widget")
    form = html.index("<form")
    assert form < html.index('name="email"') < widget
    assert widget < html.index('type="submit"') < html.index("</form>", widget)
