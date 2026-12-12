"""Wire domain event, notification, issue-export, knowledge, activity, and CI implementations at application startup."""
from dotrix_backend.modules.automation.automations import events as _events  # noqa: F401
from dotrix_backend.modules.execution.coding import github_reviews as _github_reviews  # noqa: F401
from dotrix_backend.modules.intelligence.agents import (
    activity_feed as _agent_activity_feed,  # noqa: F401
)
from dotrix_backend.modules.knowledge import service as _knowledge_service  # noqa: F401
from dotrix_backend.modules.knowledge.repo_knowledge import baseline as _baseline  # noqa: F401
from dotrix_backend.modules.operations.notifications import notify as _notify  # noqa: F401
from dotrix_backend.modules.planning.issues import render as _render  # noqa: F401
