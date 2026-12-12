"""Import every ORM model here so Base.metadata is complete for Alembic."""
from dotrix_backend.modules.automation.automations import models as _automations  # noqa: F401
from dotrix_backend.modules.execution import models as _execution  # noqa: F401
from dotrix_backend.modules.execution.coding import models as _coding  # noqa: F401
from dotrix_backend.modules.governance.audit import models as _audit  # noqa: F401
from dotrix_backend.modules.identity.api_tokens import models as _api_tokens  # noqa: F401
from dotrix_backend.modules.identity.auth import models as _auth  # noqa: F401
from dotrix_backend.modules.identity.invites import models as _invites  # noqa: F401
from dotrix_backend.modules.integrations.connectors import (
    import_models as _connector_imports,  # noqa: F401
)
from dotrix_backend.modules.integrations.connectors import models as _connectors  # noqa: F401
from dotrix_backend.modules.intelligence.agent_definitions import (
    models as _agent_definitions,  # noqa: F401
)
from dotrix_backend.modules.intelligence.agents import models as _agents  # noqa: F401
from dotrix_backend.modules.intelligence.model_keys import models as _model_keys  # noqa: F401
from dotrix_backend.modules.intelligence.research import models as _research  # noqa: F401
from dotrix_backend.modules.intelligence.rules import models as _rules  # noqa: F401
from dotrix_backend.modules.intelligence.swarm import models as _swarm  # noqa: F401
from dotrix_backend.modules.knowledge import models as _knowledge  # noqa: F401
from dotrix_backend.modules.knowledge.documents import models as _documents  # noqa: F401
from dotrix_backend.modules.knowledge.graph import models as _graph  # noqa: F401
from dotrix_backend.modules.knowledge.repo_knowledge import models as _repo_knowledge  # noqa: F401
from dotrix_backend.modules.knowledge.search import models as _search  # noqa: F401
from dotrix_backend.modules.operations.admin import models as _admin  # noqa: F401
from dotrix_backend.modules.operations.notifications import models as _notifications  # noqa: F401
from dotrix_backend.modules.planning.issues import models as _issues  # noqa: F401
from dotrix_backend.modules.workspace.projects import memory as _project_memory  # noqa: F401
from dotrix_backend.modules.workspace.projects import models as _projects  # noqa: F401
from dotrix_backend.modules.workspace.workspaces import models as _workspaces  # noqa: F401

from .base import Base

__all__ = ["Base"]
