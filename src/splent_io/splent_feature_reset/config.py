"""
reset feature configuration.

Injects environment variables into Flask app.config.

[tool.splent.config_schema] in pyproject.toml declares its type and range.
A framework that reads it (1.22.0 and later) resolves it itself right after
inject_config, so a value that is not a positive whole number stops the
start there instead of keeping the hour below. An older one leaves it to
this module.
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
