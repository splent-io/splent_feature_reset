"""
reset feature configuration.

Injects environment variables into Flask app.config.
"""

import os

#: How long a reset link works when RESET_TOKEN_MAX_AGE says nothing usable.
DEFAULT_TOKEN_MAX_AGE = 3600


def inject_config(app):
    app.config.update(
        {
            # Seconds a reset link works. One hour unless the product says
            # otherwise; a value that is not a positive number keeps the hour,
            # so a typo in a .env never makes links last for ever.
            "RESET_TOKEN_MAX_AGE": _seconds(os.getenv("RESET_TOKEN_MAX_AGE")),
        }
    )


def _seconds(value) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return DEFAULT_TOKEN_MAX_AGE
    return number if number > 0 else DEFAULT_TOKEN_MAX_AGE
