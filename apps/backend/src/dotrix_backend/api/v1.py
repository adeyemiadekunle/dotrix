from fastapi import APIRouter

from dotrix_backend.api import features, project_memory
from dotrix_backend.api import wiring as _wiring  # noqa: F401
from dotrix_backend.modules.automation.automations.router import router as automations
from dotrix_backend.modules.execution.coding.router import router as coding
from dotrix_backend.modules.execution.coding.router import workspace_router as workspace_coding
from dotrix_backend.modules.governance.audit.router import router as audit
from dotrix_backend.modules.identity.api_tokens.router import device_router, tokens_router
from dotrix_backend.modules.identity.auth.router import me_router
from dotrix_backend.modules.identity.auth.router import router as auth
from dotrix_backend.modules.identity.invites.router import router as invites
from dotrix_backend.modules.identity.invites.router import workspace_router as workspace_invites
from dotrix_backend.modules.integrations.connectors.router import (
    project_router as project_repository,
)
from dotrix_backend.modules.integrations.connectors.router import webhook_router as github_webhook
from dotrix_backend.modules.integrations.connectors.router import (
    workspace_router as workspace_github,
)
from dotrix_backend.modules.intelligence.agent_definitions.router import mine_router as my_agents
from dotrix_backend.modules.intelligence.agent_definitions.router import (
    project_router as project_agent_definitions,
)
from dotrix_backend.modules.intelligence.agent_definitions.router import (
    router as agent_definitions,
)
from dotrix_backend.modules.intelligence.agents.router import conversations_router as conversations
from dotrix_backend.modules.intelligence.agents.router import models_router as models
from dotrix_backend.modules.intelligence.agents.router import router as agents
from dotrix_backend.modules.intelligence.agents.router import threads_router as workspace_threads
from dotrix_backend.modules.intelligence.agents.router import usage_router as workspace_agent_usage
from dotrix_backend.modules.intelligence.agents.router import (
    workspace_router as workspace_approvals,
)
from dotrix_backend.modules.intelligence.agents.team_api import router as agent_team
from dotrix_backend.modules.intelligence.model_keys.router import me_router as my_models
from dotrix_backend.modules.intelligence.model_keys.router import router as model_keys
from dotrix_backend.modules.intelligence.rules.router import router as rules
from dotrix_backend.modules.intelligence.swarm.router import router as swarm
from dotrix_backend.modules.knowledge.documents.router import router as documents
from dotrix_backend.modules.knowledge.graph.router import router as graph
from dotrix_backend.modules.knowledge.repo_knowledge.router import router as repository_knowledge
from dotrix_backend.modules.knowledge.router import router as knowledge
from dotrix_backend.modules.knowledge.search.router import router as search
from dotrix_backend.modules.knowledge.search.router import workspace_router as workspace_search
from dotrix_backend.modules.operations.admin.router import router as admin
from dotrix_backend.modules.operations.notifications.router import router as notifications
from dotrix_backend.modules.operations.notifications.router import (
    settings_router as notification_settings,
)
from dotrix_backend.modules.operations.observe.router import router as observe
from dotrix_backend.modules.planning.activity.router import router as activity
from dotrix_backend.modules.planning.activity.router import workspace_router as workspace_activity
from dotrix_backend.modules.planning.issues.router import router as issues
from dotrix_backend.modules.planning.issues.router import workspace_router as workspace_issues
from dotrix_backend.modules.workspace.projects.router import router as projects
from dotrix_backend.modules.workspace.workspaces.router import router as workspaces

router = APIRouter(prefix="/v1")
router.include_router(features.router)
for module_router in (
    auth,
    admin,
    device_router,
    me_router,
    tokens_router,
    workspaces,
    workspace_invites,
    invites,
    project_memory.router,
    projects,
    knowledge,
    documents,
    agent_definitions,
    project_agent_definitions,
    my_agents,
    agents,
    conversations,
    swarm,
    models,
    workspace_approvals,
    workspace_threads,
    workspace_agent_usage,
    automations,
    graph,
    rules,
    audit,
    issues,
    workspace_issues,
    activity,
    workspace_activity,
    notifications,
    notification_settings,
    workspace_github,
    project_repository,
    repository_knowledge,
    coding,
    workspace_coding,
    github_webhook,
    model_keys,
    my_models,
    search,
    workspace_search,
    observe,
):
    router.include_router(module_router)

router.include_router(agent_team)
