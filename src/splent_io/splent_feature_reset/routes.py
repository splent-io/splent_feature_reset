from flask import current_app, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _

from splent_io.splent_feature_auth.decorators import guest_required
from splent_io.splent_feature_reset import reset_bp
from splent_io.splent_feature_reset.errors import PasswordNotChanged
from splent_io.splent_feature_reset.services import VALID, ResetService
from splent_io.splent_feature_reset.signals import reset_submitting

reset_service = ResetService()


def N_(message: str) -> str:
    """Mark a message for the catalog (pybabel reads N_). It is translated
    where it is shown, so the constant stays the English text."""
    return message


# The same answer whether or not the address has an account, so the form
# does not tell anyone which addresses are registered.
SENT = N_("If that address has an account, a link to reset its password is on its way.")
# A listener of reset-submitting (a captcha) turned the request down. It
# says nothing about the address either.
NOT_VERIFIED = N_("We could not verify this request. Please try again.")


def _refused_by_a_check() -> bool:
    """Whether a listener of reset-submitting (a captcha, a rate limit)
    turned this request down. Only an explicit False refuses, so a listener
    with nothing to say (None) lets it through."""
    results = reset_submitting.send(
        None, form=request.form, remoteip=request.remote_addr
    )
    return any(value is False for _receiver, value in results)


@reset_bp.route("/reset/forgot", methods=["GET", "POST"])
@guest_required
def forgot():
    if request.method == "POST":
        email = request.form.get("email", "")
        # Before the address is looked up, so a refused request sends no
        # mail and learns nothing about which addresses have an account.
        if _refused_by_a_check():
            flash(_(NOT_VERIFIED), "danger")
            return render_template("forgot/forgot.html", email=email)
        # Over the budget the answer is the same and no mail goes out, so
        # the form says nothing about the address either way.
        if not _over_budget(email):
            try:
                reset_service.send_reset_password_mail(email=email)
            except Exception:
                current_app.logger.exception("reset: could not send the link")
        flash(_(SENT), "success")
        return redirect(url_for("auth.login"))
    return render_template("forgot/forgot.html")


# How many links one account, and one address, may ask for in the window.
# The form mails whatever address is typed, so without a budget a script
# fills someone's inbox with links. auth's throttle counts them, shared by
# every worker, until the framework has a limiter of its own.
FORGOT_PER_ACCOUNT = 3
FORGOT_PER_SOURCE = 20
FORGOT_WINDOW_SECONDS = 3600

_budgets = None


def _over_budget(email: str) -> bool:
    """Whether this request asks for more links than its account, or the
    address it comes from, may have. A request within both is counted."""
    global _budgets
    from splent_io.splent_feature_auth.throttle import (
        SharedThrottle,
        account_identity,
        bucket_key,
    )

    if _budgets is None:
        _budgets = (
            SharedThrottle(
                "reset.forgot.account", FORGOT_PER_ACCOUNT, FORGOT_WINDOW_SECONDS
            ),
            SharedThrottle(
                "reset.forgot.source", FORGOT_PER_SOURCE, FORGOT_WINDOW_SECONDS
            ),
        )
    account, source = _budgets
    buckets = (
        (account, bucket_key(account_identity(email))),
        (source, bucket_key(request.remote_addr)),
    )
    if any(budget.retry_after(key) for budget, key in buckets):
        return True
    for budget, key in buckets:
        budget.record_failure(key)
    return False


def _link_no_longer_works(state: str):
    """The page a stale link lands on: why, and the form for a new one.

    Never a 404 or a 500. The links mailed before reset used auth's tokens
    land here too, as do links that were followed, expired or purged.
    """
    return (
        render_template("forgot/link_invalid.html", state=state),
        410,
    )


@reset_bp.after_request
def _keep_the_link_to_this_page(response):
    """A page whose address carries the token sends it nowhere else: no
    Referer to the scripts and images it loads, no copy in a cache, and,
    with auth 1.23 and later, no script of another site to read it
    (auth's keep_token_private)."""
    if request.endpoint != "reset.reset_password":
        return response
    try:
        from splent_io.splent_feature_auth.tokens import keep_token_private
    except ImportError:
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response
    return keep_token_private(response)


@reset_bp.route("/reset/password/<token>", methods=["GET", "POST"])
@guest_required
def reset_password(token):
    state = reset_service.link_state(token)
    if state != VALID:
        return _link_no_longer_works(state)

    if request.method == "POST":
        password = request.form.get("password", "")
        problem = reset_service.password_problem(
            password, request.form.get("confirm_password", "")
        )
        if problem:
            flash(problem, "danger")
            return render_template("forgot/reset_password.html"), 400
        try:
            changed = reset_service.reset_password(token, password)
        except PasswordNotChanged as error:
            flash(str(error), "danger")
            return render_template("forgot/reset_password.html"), 503
        if changed is None:
            # Followed meanwhile from another tab, expired while the person
            # typed, or the account changed under it.
            return _link_no_longer_works(reset_service.link_state(token))
        flash(_("Your password has been updated. Log in with it."), "success")
        return redirect(url_for("auth.login"))
    return render_template("forgot/reset_password.html")
