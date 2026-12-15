"""Safe user-facing errors and server-side exception logging."""

import logging

logger = logging.getLogger("juiceflow")


class JuiceFlowError(Exception):
    """Base for expected application errors whose message is safe to display."""


class ValidationError(JuiceFlowError, ValueError):
    pass


class NotFoundError(JuiceFlowError):
    pass


class ConflictError(JuiceFlowError):
    pass


def report_unexpected_error(context: str, error: BaseException) -> str:
    """Log diagnostic details privately and return a generic display message."""
    logger.exception("Unexpected error during %s", context, exc_info=error)
    return "Something went wrong. Please try again or contact your administrator."
