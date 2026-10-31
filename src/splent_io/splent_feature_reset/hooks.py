from splent_framework.hooks.template_hooks import register_template_hook
from splent_framework.managers.security_headers_manager import csp_nonce
from flask import render_template, url_for


def inject_reset_link():
    return render_template("hooks/reset_link.html")


# Under the login form only: on the sign-up page there is no password to
# forget yet (UXA-47).
register_template_hook("auth.login.form_footer", inject_reset_link)


# ── Script hooks ─────────────────────────────────────────────────────────────


def reset_scripts():
    # With the request's nonce, which a Content-Security-Policy that
    # enforces asks of every script.
    return (
        '<script src="'
        + url_for("reset.assets", subfolder="dist", filename="reset.bundle.js")
        + f'" nonce="{csp_nonce()}"></script>'
    )


register_template_hook("layout.scripts", reset_scripts)
