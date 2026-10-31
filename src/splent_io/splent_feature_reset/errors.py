"""What setting a new password through a link can fail for, besides the
link itself (ID-15).

A link that is unknown, used or expired is a state (services.link_state),
and its page says so with the form for a new one. What is left is the
database refusing the new password, a failure of the moment: it is logged
with what the driver said, and the reader is told, in their language, to
try again, never shown the driver's message or a 500.
"""

from flask_babel import lazy_gettext as _l


class PasswordNotChanged(RuntimeError):
    """The database did not take the new password. ``str(exc)`` is the
    message for the reader, in the request's language."""

    code = "password_not_changed"
    message = _l(
        "Your password could not be changed right now. The link still "
        "works, so try again in a few minutes."
    )

    def __init__(self):
        super().__init__(self.code)

    def __str__(self) -> str:
        return str(self.message)
