from datetime import datetime, timezone

from flask import abort, current_app, url_for
from itsdangerous import BadTimeSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

from splent_framework.db import db
from splent_framework.services.BaseService import BaseService
from splent_framework.services.service_locator import service_proxy
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_reset.models import ResetToken
from splent_io.splent_feature_reset.repositories import ResetRepository

TOKEN_MAX_AGE = 3600  # 1 hour
# The rule for a new password when the installed auth has no password policy
# of its own (see _auth_password_problem): the 8 characters auth's forms and
# commands asked for before it had one.
FALLBACK_MIN_PASSWORD_LENGTH = 8


def _auth_password_problem():
    """auth's password_problem, or None when the installed auth predates it.

    auth owns the password policy (passwords.py, AUTH_PASSWORD_MIN_LENGTH and
    the longest password accepted), so a reset link follows the same rule as
    every other form that sets a password. An older auth, which a product may
    still pin, has no passwords module, and then reset keeps the fixed rule
    it had before. An ImportError (no such module, or one without the
    function) and an AttributeError (a module that fails as it loads) both
    count as that older auth, so the reset page keeps working either way.
    """
    try:
        from splent_io.splent_feature_auth.passwords import password_problem
    except (ImportError, AttributeError):
        return None
    return password_problem


class ResetService(BaseService):
    def __init__(self):
        super().__init__(ResetRepository())

    def get_serializer(self):
        return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])

    def send_reset_password_mail(self, email: str) -> str | None:
        """Mail a reset link to the account the address belongs to.

        The typed address only finds the account: the database collation
        matches other spellings of an address (accents, full-width letters),
        so the link goes to the address the account was registered with and
        the token carries that address. Returns the token, or None when there
        is no such account or the mail did not go out.
        """
        user = User.query.filter_by(email=(email or "").strip()).first()
        if not user:
            return None

        s = self.get_serializer()
        token = s.dumps(user.email, salt="email-confirm")
        link = url_for("reset.reset_password", token=token, _external=True)
        body = (
            "Someone asked to reset the password of your account. If it was "
            f"you, open this link within an hour:\n\n{link}\n\n"
            "If it was not you, ignore this message: your password stays as it is."
        )
        if not service_proxy("MailService").send(user.email, "Password reset", body):
            current_app.logger.warning("reset: the link was not sent")
            return None
        return token

    def add_token(self, token: str | None):
        if token is None:
            return
        reset_token = ResetToken(token=token)
        db.session.add(reset_token)
        db.session.commit()

    def get_email_by_token(self, token: str) -> str:
        s = self.get_serializer()
        return s.loads(token, salt="email-confirm", max_age=TOKEN_MAX_AGE)

    def check_valid_token(self, token: str):
        s = self.get_serializer()
        try:
            s.loads(token, salt="email-confirm", max_age=TOKEN_MAX_AGE)
        except (SignatureExpired, BadTimeSignature):
            abort(404)

    def token_already_used(self, token: str) -> bool:
        reset_token = self.repository.get_by_column("token", token)
        if not reset_token:
            return False
        return reset_token[0].used_at is not None

    @staticmethod
    def password_problem(password: str, confirmation: str) -> str | None:
        """Why the new password cannot be used, or None when it can.

        auth's policy decides, translated, as on every other form that sets
        a password. The reset page always asks for the password twice, so
        the second copy is compared whatever AUTH_PASSWORD_CONFIRM says. A
        blank second box does not match.
        """
        policy = _auth_password_problem()
        if policy is not None:
            return policy(password, confirmation or "")
        if len(password or "") < FALLBACK_MIN_PASSWORD_LENGTH:
            return (
                f"The password needs at least {FALLBACK_MIN_PASSWORD_LENGTH} "
                "characters."
            )
        if password != confirmation:
            return "The passwords do not match."
        return None

    def reset_password(self, email: str, password: str):
        user = User.query.filter_by(email=email).first()
        # The token carries the stored address, so it must match exactly.
        if not user or user.email != email:
            abort(404)
        user.password = generate_password_hash(password)
        db.session.commit()
        service_proxy("MailService").send(
            user.email,
            "Your password was changed",
            "The password of your account was just changed. If it was not "
            "you, reset it again at once and contact the site's team.",
        )

    def mark_token_as_used(self, token: str):
        reset_token = self.repository.get_by_column("token", token)
        if reset_token:
            reset_token[0].used_at = datetime.now(timezone.utc)
            db.session.commit()
