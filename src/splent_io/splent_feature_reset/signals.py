"""Signals emitted by the reset feature.

``reset-submitting``
    Sent when someone asks for a reset link, before the address is looked
    up and before any mail goes out, with ``form`` (the posted
    ``request.form``) and ``remoteip`` (the visitor's address). Any listener
    that returns False refuses the request: the form comes back with a
    generic error, and no link is sent. reset knows nothing about captchas
    or rate limits: they listen here, as they listen to signup's
    ``signup-submitting``::

        @connect_signal("reset-submitting", "splent_feature_mycaptcha")
        def check_the_answer(sender, form=None, remoteip=None, **kwargs):
            return MyCaptchaService().verify(form.get("my-captcha"), remoteip)

    A listener draws its widget in the ``reset.form_fields`` slot of the
    page that asks for the link.
"""

from splent_framework.signals.signal_utils import define_signal

reset_submitting = define_signal("reset-submitting", "splent_feature_reset")
