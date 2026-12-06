"""Security logging for failed logins (web form AND the API token endpoint, since
both go through Django's authenticate()).

Decision: log the client address only. The `credentials` dict is deliberately
ignored: people sometimes type their password into the username box, so even the
username is not safe to write to a log. (Django already masks the password value
in `credentials`, but not the username.)

Behind a proxy, REMOTE_ADDR is the proxy's address; reading X-Forwarded-For safely
needs a trusted-proxy setting, which is a listed production improvement.
"""

import logging

from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(user_login_failed)
def log_failed_login(sender, credentials, request=None, **kwargs):
    address = request.META.get("REMOTE_ADDR") if request is not None else None
    logger.warning("login failed: ip=%s", address)
