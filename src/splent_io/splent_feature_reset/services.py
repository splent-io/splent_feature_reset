from flask import current_app
from flask_babel import gettext as _
from sqlalchemy.exc import SQLAlchemyError

from splent_framework.services.BaseService import BaseService
from splent_framework.services.service_locator import service_proxy
from splent_framework.urls import external_url_for
from splent_io.splent_feature_reset.config import DEFAULT_TOKEN_MAX_AGE
from splent_io.splent_feature_reset.errors import PasswordNotChanged
from splent_io.splent_feature_reset.repositories import ResetRepository

# The rule for a new password when the installed auth has no password policy
# of its own (see _auth_password_problem): the 8 characters auth's forms and
# commands asked for before it had one.
FALLBACK_MIN_PASSWORD_LENGTH = 8

#: What a link can be when it is opened.
VALID, USED, EXPIRED, UNKNOWN = "valid", "used", "expired", "unknown"

# Through the locator, so a feature that refines AuthenticationService is
# the one that resolves the account and sets the password.
authentication_service = service_proxy("AuthenticationService")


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


def _tokens():
    """auth's one-time tokens (auth 1.22 and later)."""
    from splent_io.splent_feature_auth.tokens import OneTimeTokenService

    return OneTimeTokenService()


def _purpose():
    from splent_io.splent_feature_auth.tokens import PASSWORD_RESET

    return PASSWORD_RESET


class ResetService(BaseService):
    """Reset links, on auth's one-time tokens.

    A link carries 32 random bytes and nothing else: no address, no
    signature to replay. auth keeps their digest, which account and which
    address the link went to, when it expires and whether it was used, and
    spends it in the same transaction that sets the new password
    (AuthenticationService.reset_password_with_token), so it works once.
    """

    def __init__(self):
        super().__init__(ResetRepository())

    @staticmethod
    def max_age() -> int:
        return int(
            current_app.config.get("RESET_TOKEN_MAX_AGE") or DEFAULT_TOKEN_MAX_AGE
        )

    def send_reset_password_mail(self, email: str) -> str | None:
        """Mail a reset link to the account the address belongs to.

        The typed address only finds the account, by its canonical form
        (auth compares it byte for byte, so an accented look-alike finds
        nothing), and the link goes to the address the account has. Nothing
        is sent for an account that is switched off. Returns the token, or
        None when there is no such account or the mail did not go out.
        """
        user = authentication_service.find_by_email(email)
        if user is None or not user.email or user.is_disabled:
            return None

        token = _tokens().issue(user, _purpose(), self.max_age(), target=user.email)
        link = external_url_for("reset.reset_password", token=token)
        minutes = max(self.max_age() // 60, 1)
        body = _(
            "Someone asked to reset the password of your account. If it was "
            "you, open this link within %(minutes)s minutes.\n\n%(link)s\n\n"
            "The link works once. If it was not you, ignore this message and "
            "your password stays as it is.",
            minutes=minutes,
            link=link,
        )
        if not service_proxy("MailService").send(user.email, _("Password reset"), body):
            current_app.logger.warning("reset: the link was not sent")
            return None
        return token

    @staticmethod
    def link_state(token: str) -> str:
        """VALID, USED, EXPIRED or UNKNOWN, for the page the link opens.

        A token of the old kind (a signed address, from before auth's
        one-time tokens) is UNKNOWN, as is one that was purged.
        """
        stored = _tokens().lookup(token, _purpose())
        if stored is None:
            return UNKNOWN
        if stored.is_used:
            return USED
        if stored.is_expired():
            return EXPIRED
        return VALID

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
            return _(
                "The password needs at least %(length)s characters.",
                length=FALLBACK_MIN_PASSWORD_LENGTH,
            )
        if password != confirmation:
            return _("The passwords do not match.")
        return None

    def reset_password(self, token: str, password: str):
        """Set the new password and spend the link, in one transaction, and
        tell the owner. Returns the account, or None when the link cannot be
        used any more (followed meanwhile, expired, or the account was
        switched off or changed its address). PasswordNotChanged when the
        database refused it: the link is still good."""
        try:
            user = authentication_service.reset_password_with_token(token, password)
        except SQLAlchemyError as exc:
            current_app.logger.exception("reset: could not set the new password")
            raise PasswordNotChanged() from exc
        if user is None:
            return None
        try:
            service_proxy("MailService").send(
                user.email,
                _("Your password was changed"),
                _(
                    "The password of your account was just changed, and every "
                    "session that was open with the old one was closed. If it "
                    "was not you, reset it again at once and contact the "
                    "site's team."
                ),
            )
        except Exception:
            current_app.logger.exception("reset: could not send the notice")
        return user
