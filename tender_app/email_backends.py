import logging
import ssl

from django.conf import settings
from django.core.mail.backends.smtp import EmailBackend
from django.utils.functional import cached_property


logger = logging.getLogger("tender_app")


class LocalGmailSMTPBackend(EmailBackend):
    """
    SMTP backend for the local SmartTender desktop setup.

    Some Windows/Python installs reject Gmail's STARTTLS certificate chain even
    when the Gmail app password is correct. Keep the normal Django SMTP behavior
    by default, but allow a local development fallback controlled by settings.
    """

    @cached_property
    def ssl_context(self):
        if getattr(settings, "EMAIL_ALLOW_INSECURE_LOCAL_TLS", False):
            logger.warning(
                "EMAIL_ALLOW_INSECURE_LOCAL_TLS is enabled; SMTP certificate "
                "verification is disabled for this local development run."
            )
            return ssl._create_unverified_context()

        return super().ssl_context
