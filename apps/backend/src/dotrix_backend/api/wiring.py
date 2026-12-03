"""Wire domain event, notification, and issue-export implementations at application startup."""
from dotrix_backend.modules.automation.automations import events as _events  # noqa: F401
from dotrix_backend.modules.operations.notifications import notify as _notify  # noqa: F401
from dotrix_backend.modules.planning.issues import render as _render  # noqa: F401
