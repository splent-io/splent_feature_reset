from flask import current_app, flash, redirect, render_template, request, url_for
from splent_io.splent_feature_auth.decorators import guest_required
from splent_io.splent_feature_reset import reset_bp
from splent_io.splent_feature_reset.services import ResetService
from splent_io.splent_feature_reset.signals import reset_submitting

reset_service = ResetService()

# The same answer whether or not the address has an account, so the form
# does not tell anyone which addresses are registered.
SENT = "If that address has an account, a link to reset its password is on its way."
# A listener of reset-submitting (a captcha) turned the request down. It
# says nothing about the address either.
NOT_VERIFIED = "We could not verify this request. Please try again."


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
            flash(NOT_VERIFIED, "danger")
            return render_template("forgot/forgot.html", email=email)
        try:
            token = reset_service.send_reset_password_mail(email=email)
            reset_service.add_token(token=token)
        except Exception:
            current_app.logger.exception("reset: could not send the link")
        flash(SENT, "success")
        return redirect(url_for("auth.login"))
    return render_template("forgot/forgot.html")


@reset_bp.route("/reset/password/<token>", methods=["GET", "POST"])
@guest_required
def reset_password(token):
    reset_service.check_valid_token(token)
    email = reset_service.get_email_by_token(token)

    if reset_service.token_already_used(token):
        flash("This reset link has already been used.", "danger")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        password = request.form.get("password", "")
        problem = reset_service.password_problem(
            password, request.form.get("confirm_password", "")
        )
        if problem:
            flash(problem, "danger")
            return render_template("forgot/reset_password.html"), 400
        reset_service.reset_password(email=email, password=password)
        reset_service.mark_token_as_used(token)
        flash("Your password has been updated!", "success")
        return redirect(url_for("auth.login"))
    return render_template("forgot/reset_password.html")
