from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_reset.services import ResetService

reset_bp = create_blueprint(__name__)


def init_feature(app):
    register_service(app, "ResetService", ResetService)
    # How long a mailed link works, for the page that asks for one to say.
    app.add_template_global(
        lambda: max(ResetService.max_age() // 60, 1), name="reset_link_minutes"
    )


def inject_context_vars(app):
    return {}
