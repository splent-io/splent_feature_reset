"""The reset pages extend shell('login'), as the login and sign-up pages do.

AUTH_LOGIN_LAYOUT when the product names one, else the application shell,
which SPLENT_SHELL_APP may point at another layout. A stand-in layout is
served for these tests next to the product's templates.
"""

import pytest
from jinja2 import ChoiceLoader, DictLoader

STAND_IN = "reset_test_shell.html"
STAND_IN_SOURCE = (
    '<!doctype html><main id="reset-test-shell">'
    "{% block content %}{% endblock %}</main>"
)


@pytest.fixture
def layouts(test_app, monkeypatch):
    """The stand-in served, and neither setting, whatever the product sets.

    Empty strings, not None: shell() reads the environment when the config
    holds None, and [tool.splent.config] puts a product's AUTH_LOGIN_LAYOUT
    there.
    """
    monkeypatch.setattr(
        test_app,
        "jinja_loader",
        ChoiceLoader([DictLoader({STAND_IN: STAND_IN_SOURCE}), test_app.jinja_loader]),
    )
    for key in ("AUTH_LOGIN_LAYOUT", "SPLENT_SHELL_APP"):
        monkeypatch.setitem(test_app.config, key, "")
        monkeypatch.delenv(key, raising=False)


def _page(test_client, path="/reset/forgot"):
    return test_client.get(path).get_data(as_text=True)


def test_the_reset_renders_in_the_application_shell_by_default(test_client, layouts):
    html = _page(test_client)

    assert 'class="form-page"' in html
    assert 'id="reset-test-shell"' not in html


@pytest.mark.parametrize("setting", ["AUTH_LOGIN_LAYOUT", "SPLENT_SHELL_APP"])
def test_the_reset_follows_the_login_shell(
    test_client, test_app, layouts, monkeypatch, setting
):
    monkeypatch.setitem(test_app.config, setting, STAND_IN)

    html = _page(test_client)

    assert 'id="reset-test-shell"' in html
    assert 'class="form-page"' in html


def test_a_link_that_does_not_work_keeps_the_login_shell(
    test_client, test_app, layouts, monkeypatch
):
    monkeypatch.setitem(test_app.config, "AUTH_LOGIN_LAYOUT", STAND_IN)

    html = _page(test_client, "/reset/password/not-a-token")

    assert 'id="reset-test-shell"' in html


def test_the_trail_leads_back_to_the_login(test_client, test_app, layouts, monkeypatch):
    """It was made of the segments of the address, 'Home > Reset > Password',
    none of which is a page."""
    source = "{% for c in breadcrumb %}[{{ c.label }}|{{ c.url }}]{% endfor %}"
    loader = ChoiceLoader([DictLoader({STAND_IN: source}), test_app.jinja_loader])
    monkeypatch.setattr(test_app, "jinja_loader", loader)
    monkeypatch.setitem(test_app.config, "AUTH_LOGIN_LAYOUT", STAND_IN)
    test_app.jinja_env.cache.clear()

    trail = _page(test_client, "/reset/password/not-a-token")
    test_app.jinja_env.cache.clear()

    assert "|/login]" in trail
    assert trail.count("[") == 3
