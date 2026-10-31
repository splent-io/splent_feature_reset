from splent_framework.db import db


class ResetToken(db.Model):
    """Deprecated: the reset links reset mailed before it used auth's
    one-time tokens (auth_token), stored in clear. Nothing writes or reads it
    any more; it stays one minor so a downgrade finds it, and goes with its
    table in the next major."""

    # Kept by the feature itself: not in the admin panel's generic screens.
    __admin_internal__ = True

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(256), unique=True, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f"Reset<{self.id}>"
